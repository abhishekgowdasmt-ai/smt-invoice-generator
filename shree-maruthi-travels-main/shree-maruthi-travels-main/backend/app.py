import os
import sys
import sqlite3
import threading
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from flask import Flask, request, jsonify, render_template, redirect, send_from_directory, Response, make_response
from dotenv import load_dotenv
from itsdangerous import BadSignature, SignatureExpired
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

base_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(base_dir, '..', '.env'))
load_dotenv(os.path.join(base_dir, '.env'))
if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

# Zoho Sheet integration
try:
    from zoho_sheet import append_inquiry_to_sheet
except ImportError:
    append_inquiry_to_sheet = None
    print("[WARN] zoho_sheet module not found — Zoho integration disabled")

from rac_api import rac_bp
import staff_auth
import driver_auth
import client_auth
import dev_postgres
import operations_duty
import operations_finance
import operations_driver_app
import operations_driver_otp
import operations_client_portal
import operations_reports
import operations_notifications
import operations_gps
import operations_ets
import inquiry_email
import shared_api_contracts

dev_postgres.check_development_database()

# Resolve template and static folder relative to this file
site_root = os.path.abspath(os.path.join(base_dir, '..'))
template_dir = os.path.join(base_dir, '..', 'frontend', 'templates')
static_dir = os.path.join(base_dir, '..', 'frontend', 'static')
db_path = os.path.join(base_dir, 'database.db')
invoices_dir = os.path.join(site_root, 'tools', 'invoices')
trips_dir = os.path.join(site_root, 'tools', 'trips')
rac_dist_dir = os.path.join(site_root, 'rac', 'frontend', 'dist')
client_portal_dir = os.path.abspath(os.path.join(base_dir, '..', '..', '..', 'client_portal'))
STAFF_COOKIE = staff_auth.STAFF_COOKIE
CLIENT_COOKIE = client_auth.CLIENT_COOKIE
RAC_FRONTEND_URL = os.environ.get('RAC_FRONTEND_URL', 'http://127.0.0.1:5173')

app = Flask(
    __name__,
    template_folder=os.path.abspath(template_dir),
    static_folder=os.path.abspath(static_dir)
)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
@app.context_processor
def inject_now():
    return {
        'now': datetime.utcnow,
        'site_url': os.environ.get('PUBLIC_SITE_URL') or 'https://www.shreemaruthitravels.com',
        'staff': staff_auth.current_staff(),
        'google_login': staff_auth.google_configured(),
        'can_od': staff_auth.can_od(),
    }


def _zoho_ok():
    try:
        from zoho_sheet import zoho_configured
        return zoho_configured()
    except Exception:
        return False


def _cookie_secure():
    return request.is_secure or request.headers.get('X-Forwarded-Proto', '').split(',')[0].strip().lower() == 'https'


def _is_loopback():
    host = (request.host or '').split(',')[0].strip().split(':')[0].strip('[]').lower()
    remote = (request.remote_addr or '').lower()
    return host in ('localhost', '127.0.0.1', '::1') and remote in ('127.0.0.1', '::1')


def _google_redirect_uri():
    proto = (request.headers.get('X-Forwarded-Proto') or request.scheme or 'https').split(',')[0].strip().lower()
    host = (request.headers.get('X-Forwarded-Host') or request.host or '').split(',')[0].strip()
    if not host.startswith('127.0.0.1') and not host.startswith('localhost'):
        proto = 'https'
    return f'{proto}://{host}/admin/google/callback'


def accepted_staff():
    """Staff cookie, plus a local database check when development PostgreSQL is configured."""
    staff = staff_auth.current_staff()
    if not staff:
        return None
    if dev_postgres.local_development_dsn() is None:
        return staff
    found = dev_postgres.resolve_login_identity(staff.get('email'))
    expected = staff_auth.postgres_role_for(staff.get('email'))
    if not found.get('ok') or found.get('role') != expected:
        return None
    return staff


def is_staff_request():
    return accepted_staff() is not None


def require_staff_page():
    if is_staff_request():
        return None
    return redirect('/admin')


def require_od_page():
    denied = require_staff_page()
    if denied:
        return denied
    if staff_auth.can_od():
        return None
    return render_template('admin_forbidden.html', message='Only Abhishek and the company Gmail can open the OD workspace.'), 403


def _set_staff_cookie(resp, token):
    resp.set_cookie(
        STAFF_COOKIE,
        token,
        path='/',
        httponly=True,
        samesite='Lax',
        secure=_cookie_secure(),
        max_age=60 * 60 * 12,
    )
    return resp


def _clear_staff_cookie(resp):
    resp.delete_cookie(
        STAFF_COOKIE,
        path='/',
        httponly=True,
        samesite='Lax',
        secure=_cookie_secure(),
    )
    return resp


def _local_identity_rejected(email):
    """Production without a local database URL keeps the existing allowlist session."""
    if dev_postgres.local_development_dsn() is None:
        return False
    found = dev_postgres.resolve_login_identity(email)
    expected = staff_auth.postgres_role_for(email)
    if not found.get('ok') or found.get('role') != expected:
        print(f"[WARN] Local staff identity rejected: {found.get('reason') or 'unavailable'}")
        return True
    return False


app.register_blueprint(rac_bp, url_prefix='/api/v1')


# Local development branch directory. Production without a localhost database URL returns 503.
@app.route('/api/branches', methods=['GET'])
def api_branches():
    include_inactive = (request.args.get('include_inactive') or '').strip().lower() in ('1', 'true', 'yes')
    rows = dev_postgres.list_branches(include_inactive=include_inactive)
    if rows is None:
        return jsonify({'success': False, 'message': 'Branch directory is not available'}), 503
    return jsonify({'success': True, 'data': rows})


def _operations_actor():
    staff = accepted_staff()
    if not staff:
        return None, (jsonify({'success': False, 'message': 'Sign in required'}), 401)
    if dev_postgres.local_development_dsn() is None:
        return None, (jsonify({'success': False, 'message': 'Booking register is not available'}), 503)
    found = dev_postgres.resolve_login_identity(staff.get('email'))
    if not found.get('ok') or found.get('role') not in ('owner', 'staff'):
        if found.get('role') in ('driver', 'client'):
            return None, (jsonify({'success': False, 'message': 'Only a supervisor can manage bookings'}), 403)
        return None, (jsonify({'success': False, 'message': 'Sign in required'}), 401)
    return found['id'], None


def _driver_actor():
    if dev_postgres.local_development_dsn() is None:
        return None, (jsonify({'success': False, 'message': 'Driver services are not available'}), 503)
    token = driver_auth.bearer_token(request.headers.get(driver_auth.DRIVER_HEADER))
    session = driver_auth.read_token(token)
    if not session:
        return None, (jsonify({'success': False, 'message': 'Sign in required'}), 401)
    return session['user_id'], None


def _driver_api_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'Driver services are not available'}), 503
    if result.get('ok'):
        payload = {'success': True}
        for key, value in result.items():
            if key in ('ok',):
                continue
            payload[key] = value
        return jsonify(payload), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'Driver request could not be completed'
    return (
        jsonify(shared_api_contracts.error_payload(message, error)),
        shared_api_contracts.http_status_for_error(error),
    )


def _booking_for_notification(booking_id):
    """Load booking ids needed for post-commit notification emits.

    Runs as the bootstrap owner after the duty write already committed under the
    driver role. Drivers cannot EXECUTE post_client_notification (016), so client
    alerts are posted by the owner actor using only the server-known booking id.
    """
    booking_id = dev_postgres._parse_uuid(booking_id)
    owner_id = dev_postgres._bootstrap_owner_id()
    if booking_id is None or owner_id is None:
        return None, None
    rows = dev_postgres._rows_as_owner(
        """
        SELECT id::text, company_id::text, branch_id::text, status, origin,
               source_booking_id
        FROM bookings
        WHERE id = %s::uuid
        """,
        (booking_id,),
    )
    if not rows:
        return owner_id, None
    row = rows[0]
    return owner_id, {
        'id': row[0],
        'company_id': row[1],
        'branch_id': row[2],
        'status': row[3],
        'origin': row[4],
        'source_booking_id': row[5],
    }


def _emit_after_driver_duty(result):
    """Best-effort client/staff notifications after a successful driver duty write."""
    if not result or not result.get('ok'):
        return
    duty = result.get('duty') or {}
    booking_id = duty.get('booking_id')
    if not booking_id:
        return
    try:
        owner_id, booking = _booking_for_notification(booking_id)
        if not owner_id or not booking:
            return
        assignment_status = duty.get('assignment_status')
        booking_status = duty.get('booking_status') or booking.get('status')
        if assignment_status == 'rejected':
            operations_notifications.emit_driver_reject_staff(
                owner_id,
                booking,
                None,
                duty.get('rejection_reason'),
            )
            return
        if booking_status in ('assigned', 'accepted', 'started', 'completed', 'cancelled'):
            operations_notifications.emit_assignment_client_update(
                owner_id, booking, booking_status
            )
    except Exception:
        return


def _driver_duty_response(result):
    response = _driver_api_response(result)
    try:
        _emit_after_driver_duty(result)
    except Exception:
        pass
    return response


def _client_actor():
    if dev_postgres.local_development_dsn() is None:
        return None, (jsonify({'success': False, 'message': 'Client portal is not available'}), 503)
    session = client_auth.read_token(request.cookies.get(CLIENT_COOKIE))
    if not session:
        return None, (jsonify({'success': False, 'message': 'Sign in required'}), 401)
    return session['user_id'], None


def _client_api_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'Client portal is not available'}), 503
    if result.get('ok'):
        payload = {'success': True}
        for key, value in result.items():
            if key == 'ok':
                continue
            payload[key] = value
        return jsonify(payload), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'Client request could not be completed'
    return (
        jsonify(shared_api_contracts.error_payload(message, error)),
        shared_api_contracts.http_status_for_error(error),
    )


def _set_client_cookie(resp, token):
    resp.set_cookie(
        CLIENT_COOKIE,
        token,
        path='/',
        httponly=True,
        samesite='Lax',
        secure=_cookie_secure(),
        max_age=60 * 60 * 12,
    )
    return resp


def _clear_client_cookie(resp):
    resp.delete_cookie(
        CLIENT_COOKIE,
        path='/',
        httponly=True,
        samesite='Lax',
        secure=_cookie_secure(),
    )
    return resp


def _operations_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'Booking register is not available'}), 503
    if result.get('ok'):
        data = result.get('bookings', result.get('booking'))
        if data is None:
            # GPS / trail / other ops payloads that are not booking lists.
            data = {
                key: result[key]
                for key in result
                if key not in ('ok', 'error', 'message')
            }
        payload = {'success': True, 'data': data}
        return jsonify(payload), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'Booking request could not be completed'
    return (
        jsonify(shared_api_contracts.error_payload(message, error)),
        shared_api_contracts.http_status_for_error(error),
    )


def _operation_booking_filters():
    branch = (request.args.get('branch') or '').strip()
    branch_id = None
    if branch:
        branch_id = dev_postgres._parse_uuid(branch)
        if branch_id is None:
            maps = dev_postgres._branch_maps()
            if maps is None:
                return None
            by_code, _ = maps
            found = by_code.get(branch.upper())
            if found is None:
                return {'error': 'invalid', 'message': 'Branch filter is not valid.'}
            branch_id = found['id']
    trip_raw = request.args.get('trip_date')
    trip_date = None
    if trip_raw not in (None, ''):
        trip_date = dev_postgres._clean_date(trip_raw)
    status = (request.args.get('status') or '').strip().lower() or None
    origin = (request.args.get('origin') or '').strip().lower() or None
    if origin and origin not in shared_api_contracts.BOOKING_ORIGINS:
        return {'error': 'invalid', 'message': 'Origin filter is not valid.'}
    search = (request.args.get('search') or '').strip()
    if len(search) > 80:
        return {'error': 'invalid', 'message': 'Search is too long.'}
    return {
        'branch_id': branch_id,
        'trip_date': trip_date,
        'status': status,
        'origin': origin,
        'search': search or None,
    }


@app.route('/api/operations/dashboard', methods=['GET'])
def api_operations_dashboard():
    """Supervisor home board: booking/driver/vehicle counts under RLS."""
    user_id, denied = _operations_actor()
    if denied:
        return denied
    branch = (request.args.get('branch') or '').strip()
    branch_id = None
    if branch:
        branch_id = dev_postgres._parse_uuid(branch)
        if branch_id is None:
            maps = dev_postgres._branch_maps()
            if maps is None:
                return jsonify({'success': False, 'message': 'Operations dashboard is not available'}), 503
            by_code, _ = maps
            found = by_code.get(branch.upper())
            if found is None:
                return jsonify({'success': False, 'message': 'Branch filter is not valid.'}), 400
            branch_id = found['id']
    result = operations_duty.operations_dashboard(user_id, branch_id=branch_id)
    if result is None:
        return jsonify({'success': False, 'message': 'Operations dashboard is not available'}), 503
    if not result.get('ok'):
        return (
            jsonify(shared_api_contracts.error_payload(
                result.get('message') or 'Operations dashboard is not available',
                result.get('error'),
            )),
            shared_api_contracts.http_status_for_error(result.get('error')),
        )
    return jsonify({'success': True, 'data': result.get('data') or {}})


def _report_filters_from_request():
    branch = (request.args.get('branch') or '').strip()
    branch_id = None
    if branch:
        branch_id = dev_postgres._parse_uuid(branch)
        if branch_id is None:
            maps = dev_postgres._branch_maps()
            if maps is None:
                return None
            by_code, _ = maps
            found = by_code.get(branch.upper())
            if found is None:
                return {'error': 'invalid', 'message': 'Branch filter is not valid.'}
            branch_id = found['id']
    return {
        'date_from': request.args.get('from') or request.args.get('date_from'),
        'date_to': request.args.get('to') or request.args.get('date_to'),
        'branch_id': branch_id,
        'company_id': request.args.get('company_id'),
        'driver_id': request.args.get('driver_id'),
        'vehicle_id': request.args.get('vehicle_id'),
        'status': (request.args.get('status') or '').strip().lower() or None,
        'origin': (request.args.get('origin') or '').strip().lower() or None,
        'invoice_status': (request.args.get('invoice_status') or '').strip().lower() or None,
        'include_reversed': request.args.get('include_reversed'),
        'payout_status': (request.args.get('payout_status') or '').strip().lower() or None,
        'category': request.args.get('category'),
        'expense_status': (request.args.get('expense_status') or '').strip().lower() or None,
    }


def _report_response(result):
    if result is None:
        return jsonify({'success': False, 'message': 'Reports are not available'}), 503
    if result.get('ok') and result.get('content_type', '').startswith('text/csv'):
        resp = Response(result['body'], mimetype=result['content_type'])
        resp.headers['Content-Disposition'] = 'attachment; filename="%s"' % result['filename']
        return resp
    if result.get('ok'):
        payload = {k: v for k, v in result.items() if k != 'ok'}
        return jsonify({'success': True, 'data': payload})
    return (
        jsonify(shared_api_contracts.error_payload(
            result.get('message') or 'Report could not be loaded',
            result.get('error'),
        )),
        shared_api_contracts.http_status_for_error(result.get('error')),
    )


@app.route('/api/reports/<report_name>', methods=['GET'])
def api_reports(report_name):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    filters = _report_filters_from_request()
    if filters is None:
        return jsonify({'success': False, 'message': 'Reports are not available'}), 503
    if filters.get('error'):
        return jsonify({'success': False, 'message': filters['message']}), 400
    export = (request.args.get('export') or '').strip().lower()
    if export == 'csv':
        return _report_response(operations_reports.export_report_csv(user_id, report_name, **filters))
    return _report_response(operations_reports.run_report(user_id, report_name, **filters))


@app.route('/api/operations/notifications', methods=['GET'])
def api_staff_notifications():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    result = operations_notifications.list_staff_notifications(user_id)
    if result is None:
        return jsonify({'success': False, 'message': 'Notifications are not available'}), 503
    if not result.get('ok'):
        return (
            jsonify(shared_api_contracts.error_payload(
                result.get('message') or 'Notifications are not available',
                result.get('error'),
            )),
            shared_api_contracts.http_status_for_error(result.get('error')),
        )
    return jsonify({
        'success': True,
        'data': {
            'notifications': result.get('notifications') or [],
            'unread_count': result.get('unread_count') or 0,
        },
    })


@app.route('/api/operations/notifications/<notification_id>/read', methods=['POST'])
def api_staff_notification_read(notification_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    result = operations_notifications.mark_staff_notification_read(user_id, notification_id)
    if result is None:
        return jsonify({'success': False, 'message': 'Notifications are not available'}), 503
    if not result.get('ok'):
        return (
            jsonify(shared_api_contracts.error_payload(
                result.get('message') or 'Notification was not found',
                result.get('error'),
            )),
            shared_api_contracts.http_status_for_error(result.get('error')),
        )
    return jsonify({'success': True, 'data': {'id': result.get('id')}})


@app.route('/api/operations/bookings', methods=['GET', 'POST'])
def api_operation_bookings():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    if request.method == 'GET':
        filters = _operation_booking_filters()
        if filters is None:
            return jsonify({'success': False, 'message': 'Booking register is not available'}), 503
        if filters.get('error'):
            return jsonify({'success': False, 'message': filters['message']}), 400
        return _operations_response(dev_postgres.list_operation_bookings(
            user_id,
            branch_id=filters['branch_id'],
            trip_date=filters['trip_date'],
            status=filters['status'],
            origin=filters.get('origin'),
            search=filters['search'],
        ))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Booking details are not valid.'}), 400
    return _operations_response(dev_postgres.create_operation_booking(user_id, payload), created=True)


@app.route('/api/operations/bookings/<booking_id>', methods=['PATCH'])
def api_operation_booking_update(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Booking details are not valid.'}), 400
    return _operations_response(dev_postgres.update_operation_booking(user_id, booking_id, payload))


def _operations_duty_payload(result):
    if not result or not result.get('ok'):
        return None
    data = {}
    for key in ('booking', 'assignment', 'assignments', 'previous_assignment',
                'session', 'events'):
        if key in result:
            data[key] = result[key]
    if len(data) == 1 and 'booking' in data:
        return data['booking']
    if not data and 'booking' in result:
        return result['booking']
    return data or result.get('booking')


def _operations_duty_response(user_id, result, *, emit_notifications=True):
    """Serialize duty results. Notification emits are mutation-only.

    GET trip/assignment/history routes must pass emit_notifications=False so
    reads never create inbox rows (including spurious staff-reject keys when
    booking is absent from the payload).
    """
    if result is None:
        return jsonify({'success': False, 'message': 'Booking register is not available'}), 503
    if not result.get('ok'):
        return _operations_response(result)
    payload = {'success': True, 'data': _operations_duty_payload(result)}
    notices = []
    if result.get('notify'):
        notices.append(result['notify'])
    notices.extend(result.get('notify_list') or [])
    if notices:
        deliveries = []
        for notice in notices:
            try:
                deliveries.append(operations_duty.deliver_operation_whatsapp(user_id, notice))
            except Exception:
                deliveries.append({
                    'sent': False,
                    'send_status': 'ready',
                    'error': 'WhatsApp delivery failed after the duty change was saved.',
                })
        payload['whatsapp'] = deliveries[0] if len(deliveries) == 1 else deliveries
    if emit_notifications:
        try:
            booking = result.get('booking')
            assignment = result.get('assignment') or {}
            if isinstance(booking, dict) and booking.get('id'):
                status = booking.get('status') or assignment.get('status')
                if status in ('assigned', 'accepted', 'started', 'completed', 'cancelled'):
                    operations_notifications.emit_assignment_client_update(user_id, booking, status)
                if assignment.get('status') == 'rejected':
                    operations_notifications.emit_driver_reject_staff(
                        user_id,
                        booking,
                        assignment.get('driver_id'),
                        assignment.get('rejection_reason'),
                    )
        except Exception:
            pass
    return jsonify(payload), 200


@app.route('/api/operations/assignable-drivers', methods=['GET'])
def api_operations_assignable_drivers():
    """Verified active drivers for duty assignment (owner and staff under RLS)."""
    user_id, denied = _operations_actor()
    if denied:
        return denied
    result = operations_duty.list_assignable_drivers(user_id)
    return _operations_response(result)


@app.route('/api/operations/assignable-vehicles', methods=['GET'])
def api_operations_assignable_vehicles():
    """Active vehicles for duty assignment (owner and staff under RLS)."""
    user_id, denied = _operations_actor()
    if denied:
        return denied
    result = operations_duty.list_assignable_vehicles(user_id)
    return _operations_response(result)


@app.route('/api/operations/bookings/<booking_id>/assign', methods=['POST'])
def api_operation_booking_assign(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _operations_duty_response(
        user_id, operations_duty.assign_booking(user_id, booking_id, payload)
    )


@app.route('/api/operations/bookings/<booking_id>/reassign', methods=['POST'])
def api_operation_booking_reassign(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _operations_duty_response(
        user_id, operations_duty.reassign_booking(user_id, booking_id, payload)
    )


@app.route('/api/operations/bookings/<booking_id>/unassign', methods=['POST'])
def api_operation_booking_unassign(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _operations_duty_response(
        user_id, operations_duty.unassign_booking(user_id, booking_id, payload)
    )


@app.route('/api/operations/bookings/<booking_id>/cancel', methods=['POST'])
def api_operation_booking_cancel(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _operations_duty_response(
        user_id, operations_duty.cancel_booking(user_id, booking_id, payload)
    )


@app.route('/api/operations/bookings/<booking_id>/start', methods=['POST'])
def api_operation_booking_start(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id, operations_duty.start_trip(user_id, booking_id)
    )


@app.route('/api/operations/bookings/<booking_id>/complete', methods=['POST'])
def api_operation_booking_complete(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id, operations_duty.complete_trip(user_id, booking_id)
    )


@app.route('/api/operations/bookings/<booking_id>/assignment', methods=['GET'])
def api_operation_booking_assignment(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id,
        operations_duty.get_booking_assignment(user_id, booking_id),
        emit_notifications=False,
    )


@app.route('/api/operations/bookings/<booking_id>/assignments', methods=['GET'])
def api_operation_booking_assignments(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id,
        operations_duty.list_booking_assignments(user_id, booking_id),
        emit_notifications=False,
    )


@app.route('/api/operations/bookings/<booking_id>/trip', methods=['GET'])
def api_operation_booking_trip(booking_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id,
        operations_duty.get_trip_status(user_id, booking_id),
        emit_notifications=False,
    )


@app.route('/api/operations/assignments/<assignment_id>/accept', methods=['POST'])
def api_operation_assignment_accept(assignment_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id, operations_duty.accept_assignment(user_id, assignment_id)
    )


@app.route('/api/operations/assignments/<assignment_id>/reject', methods=['POST'])
def api_operation_assignment_reject(assignment_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _operations_duty_response(
        user_id, operations_duty.reject_assignment(user_id, assignment_id, payload)
    )


@app.route('/api/operations/assignments/<assignment_id>/resend-message', methods=['POST'])
def api_operation_assignment_resend(assignment_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id, operations_duty.resend_assignment_message(user_id, assignment_id)
    )


@app.route('/api/operations/assignments/<assignment_id>/events', methods=['GET'])
def api_operation_assignment_events(assignment_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_duty_response(
        user_id,
        operations_duty.list_assignment_events(user_id, assignment_id),
        emit_notifications=False,
    )


@app.route('/api/operations/assignments/<assignment_id>/vehicle', methods=['PATCH'])
def api_operation_assignment_vehicle(assignment_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _operations_duty_response(
        user_id, operations_duty.set_assignment_vehicle(user_id, assignment_id, payload)
    )


# --- Driver Android application APIs (Bearer token; identity from session) ---

@app.route('/api/driver/login', methods=['POST'])
def api_driver_login():
    payload = request.get_json(silent=True) or {}
    return _driver_api_response(
        operations_driver_app.authenticate_driver(payload.get('phone'), payload.get('password'))
    )


@app.route('/api/driver/otp/request', methods=['POST'])
def api_driver_otp_request():
    payload = request.get_json(silent=True) or {}
    return _driver_api_response(
        operations_driver_otp.request_otp(payload.get('phone'), payload.get('purpose'))
    )


@app.route('/api/driver/otp/login', methods=['POST'])
def api_driver_otp_login():
    payload = request.get_json(silent=True) or {}
    return _driver_api_response(
        operations_driver_otp.verify_otp_login(payload.get('phone'), payload.get('code'))
    )


@app.route('/api/driver/otp/reset-password', methods=['POST'])
def api_driver_otp_reset_password():
    payload = request.get_json(silent=True) or {}
    return _driver_api_response(
        operations_driver_otp.reset_password_with_otp(
            payload.get('phone'),
            payload.get('code'),
            payload.get('new_password') or payload.get('password'),
        )
    )


@app.route('/api/driver/logout', methods=['POST'])
def api_driver_logout():
    # Tokens are signed and short-lived; clients discard local storage.
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return jsonify({'success': True, 'message': 'Signed out.'})


@app.route('/api/driver/session', methods=['GET'])
def api_driver_session():
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(operations_driver_app.session_profile(user_id))


@app.route('/api/driver/dashboard', methods=['GET'])
def api_driver_dashboard():
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(operations_driver_app.dashboard(user_id))


@app.route('/api/driver/duties', methods=['GET'])
def api_driver_duties():
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(
        operations_driver_app.list_duties(user_id, request.args.get('filter'))
    )


@app.route('/api/driver/duties/<assignment_id>', methods=['GET'])
def api_driver_duty_detail(assignment_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(operations_driver_app.get_duty(user_id, assignment_id))


@app.route('/api/driver/duties/<assignment_id>/accept', methods=['POST'])
def api_driver_duty_accept(assignment_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_duty_response(operations_driver_app.accept_duty(user_id, assignment_id))


@app.route('/api/driver/duties/<assignment_id>/reject', methods=['POST'])
def api_driver_duty_reject(assignment_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _driver_duty_response(
        operations_driver_app.reject_duty(user_id, assignment_id, payload)
    )


@app.route('/api/driver/duties/<assignment_id>/start', methods=['POST'])
def api_driver_duty_start(assignment_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _driver_duty_response(
        operations_driver_app.start_trip(user_id, assignment_id, payload)
    )


@app.route('/api/driver/duties/<assignment_id>/complete', methods=['POST'])
def api_driver_duty_complete(assignment_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _driver_duty_response(
        operations_driver_app.complete_trip(user_id, assignment_id, payload)
    )


@app.route('/api/driver/duties/<assignment_id>/gps', methods=['POST'])
def api_driver_duty_gps(assignment_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _driver_api_response(
        operations_gps.append_driver_location(user_id, assignment_id, payload)
    )


@app.route('/api/driver/duties/<assignment_id>/gps', methods=['GET'])
def api_driver_duty_gps_trail(assignment_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(
        operations_gps.list_assignment_trail(user_id, assignment_id)
    )


@app.route('/api/driver/notifications', methods=['GET'])
def api_driver_notifications():
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(operations_driver_app.list_notifications(user_id))


@app.route('/api/driver/notifications/<notification_id>/read', methods=['POST'])
def api_driver_notification_read(notification_id):
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(
        operations_driver_app.mark_notification_read(user_id, notification_id)
    )


@app.route('/api/driver/payouts', methods=['GET'])
def api_driver_payouts():
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(operations_driver_app.list_payouts(user_id))


@app.route('/api/driver/profile', methods=['GET'])
def api_driver_profile():
    user_id, denied = _driver_actor()
    if denied:
        return denied
    return _driver_api_response(operations_driver_app.session_profile(user_id))


# --- Client web portal APIs (httpOnly cookie; company isolation via RLS) ---

@app.route('/api/client/login', methods=['POST'])
def api_client_login():
    payload = request.get_json(silent=True) or {}
    result = operations_client_portal.authenticate_client(
        payload.get('email'), payload.get('password')
    )
    if result is None:
        return jsonify({'success': False, 'message': 'Client portal is not available'}), 503
    if not result.get('ok'):
        return _client_api_response(result)
    resp = make_response(jsonify({
        'success': True,
        'user': result['user'],
        'company': result['company'],
    }))
    return _set_client_cookie(resp, result['token'])


@app.route('/api/client/logout', methods=['POST'])
def api_client_logout():
    resp = make_response(jsonify({'success': True, 'message': 'Signed out.'}))
    return _clear_client_cookie(resp)


@app.route('/api/client/session', methods=['GET'])
def api_client_session():
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(operations_client_portal.session_profile(user_id))


@app.route('/api/client/dashboard', methods=['GET'])
def api_client_dashboard():
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(operations_client_portal.dashboard(user_id))


@app.route('/api/client/notifications', methods=['GET'])
def api_client_notifications():
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(operations_notifications.list_client_notifications(user_id))


@app.route('/api/client/notifications/<notification_id>/read', methods=['POST'])
def api_client_notification_read(notification_id):
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(
        operations_notifications.mark_client_notification_read(user_id, notification_id)
    )


@app.route('/api/client/bookings', methods=['GET', 'POST'])
def api_client_bookings():
    user_id, denied = _client_actor()
    if denied:
        return denied
    if request.method == 'GET':
        return _client_api_response(operations_client_portal.list_bookings(
            user_id,
            status=request.args.get('status'),
            search=request.args.get('search'),
        ))
    payload = request.get_json(silent=True) or {}
    result = operations_client_portal.create_booking_request(user_id, payload)
    if (
        result
        and result.get('ok')
        and result.get('booking')
        and not result.get('already')
    ):
        try:
            operations_notifications.emit_after_client_booking(user_id, result['booking'])
        except Exception:
            pass
    return _client_api_response(result, created=True)


@app.route('/api/client/bookings/<booking_id>', methods=['GET', 'PATCH'])
def api_client_booking_detail(booking_id):
    user_id, denied = _client_actor()
    if denied:
        return denied
    if request.method == 'GET':
        return _client_api_response(operations_client_portal.get_booking(user_id, booking_id))
    payload = request.get_json(silent=True) or {}
    return _client_api_response(
        operations_client_portal.update_booking_request(user_id, booking_id, payload)
    )


@app.route('/api/client/bookings/<booking_id>/cancel', methods=['POST'])
def api_client_booking_cancel(booking_id):
    user_id, denied = _client_actor()
    if denied:
        return denied
    result = operations_client_portal.cancel_booking_request(user_id, booking_id)
    if result and result.get('ok') and result.get('booking'):
        try:
            operations_notifications.emit_assignment_client_update(
                user_id, result['booking'], 'cancelled'
            )
        except Exception:
            pass
    return _client_api_response(result)


@app.route('/api/client/trips', methods=['GET'])
def api_client_trips():
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(
        operations_client_portal.list_trips(user_id, request.args.get('filter'))
    )


@app.route('/api/client/invoices', methods=['GET'])
def api_client_invoices():
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(operations_client_portal.list_invoices(user_id))


@app.route('/api/client/invoices/<invoice_id>', methods=['GET'])
def api_client_invoice_detail(invoice_id):
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(operations_client_portal.get_invoice(user_id, invoice_id))


@app.route('/api/client/payments', methods=['GET'])
def api_client_payments():
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(operations_client_portal.list_payments(user_id))


@app.route('/api/client/profile', methods=['GET', 'PATCH'])
def api_client_profile():
    user_id, denied = _client_actor()
    if denied:
        return denied
    if request.method == 'GET':
        return _client_api_response(operations_client_portal.session_profile(user_id))
    payload = request.get_json(silent=True) or {}
    return _client_api_response(operations_client_portal.update_profile(user_id, payload))


@app.route('/api/client/support', methods=['GET'])
def api_client_support():
    user_id, denied = _client_actor()
    if denied:
        return denied
    return _client_api_response(operations_client_portal.support_info())


@app.route('/client/')
@app.route('/client/<path:asset_path>')
def client_portal(asset_path='index.html'):
    if not os.path.isdir(client_portal_dir):
        return jsonify({'success': False, 'message': 'Client portal is not installed'}), 404
    safe = asset_path.replace('\\', '/').lstrip('/')
    if '..' in safe.split('/'):
        return jsonify({'success': False, 'message': 'Not found'}), 404
    if safe == '' or safe.endswith('/'):
        safe = 'index.html'
    full = os.path.normpath(os.path.join(client_portal_dir, safe))
    if not full.startswith(os.path.normpath(client_portal_dir)):
        return jsonify({'success': False, 'message': 'Not found'}), 404
    if not os.path.isfile(full):
        # SPA fallback
        full = os.path.join(client_portal_dir, 'index.html')
    directory, filename = os.path.split(full)
    return send_from_directory(directory, filename)


def _finance_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'Financial register is not available'}), 503
    if result.get('ok'):
        data = {
            key: result[key]
            for key in (
                'invoice', 'invoices', 'lines', 'payments', 'payment', 'idempotent',
                'payout', 'payouts', 'expense', 'expenses', 'settlement',
                'dashboard', 'bookings', 'bank',
                'items', 'summary', 'sla_hours',
                'booking_id', 'rate_mode', 'rate', 'units', 'amount', 'distance_source',
            )
            if key in result
        }
        if set(data) <= {'invoices'}:
            data = data.get('invoices')
        elif set(data) <= {'payouts'}:
            data = data.get('payouts')
        elif set(data) <= {'expenses'}:
            data = data.get('expenses')
        elif set(data) <= {'bookings'}:
            data = data.get('bookings')
        elif set(data) <= {'dashboard'}:
            data = data.get('dashboard')
        elif set(data) <= {'settlement'}:
            data = data.get('settlement')
        elif set(data) <= {'bank'}:
            data = data.get('bank')
        elif set(data) <= {'payout'}:
            data = data.get('payout')
        elif set(data) <= {'expense'}:
            data = data.get('expense')
        elif set(data) <= {'invoice'}:
            data = data.get('invoice')
        return jsonify({'success': True, 'data': data}), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'Financial request could not be completed'
    return (
        jsonify(shared_api_contracts.error_payload(message, error)),
        shared_api_contracts.http_status_for_error(error),
    )


def _finance_branch_arg():
    branch = (request.args.get('branch') or '').strip()
    if not branch:
        return None, None
    branch_id = dev_postgres._parse_uuid(branch)
    if branch_id is not None:
        return branch_id, None
    maps = dev_postgres._branch_maps()
    if maps is None:
        return None, {'error': 'unavailable', 'message': 'Financial register is not available'}
    by_code, _ = maps
    found = by_code.get(branch.upper())
    if found is None:
        return None, {'error': 'invalid', 'message': 'Branch filter is not valid.'}
    return found['id'], None


@app.route('/api/finance/bank-details', methods=['GET'])
def api_finance_bank_details():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _finance_response(operations_finance.bank_details(user_id))


@app.route('/api/finance/dashboard', methods=['GET'])
def api_finance_dashboard():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    branch_id, err = _finance_branch_arg()
    if err:
        return _finance_response(err)
    return _finance_response(operations_finance.finance_dashboard(
        user_id,
        branch_id=branch_id,
        date_from=request.args.get('from'),
        date_to=request.args.get('to'),
    ))


@app.route('/api/finance/invoices', methods=['GET', 'POST'])
def api_finance_invoices():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    if request.method == 'GET':
        branch_id, err = _finance_branch_arg()
        if err:
            return _finance_response(err)
        company_id = dev_postgres._parse_uuid(request.args.get('company_id'))
        if request.args.get('company_id') and company_id is None:
            return jsonify({'success': False, 'message': 'Company filter is not valid.'}), 400
        return _finance_response(operations_finance.list_invoices(
            user_id,
            branch_id=branch_id,
            company_id=company_id,
            status=(request.args.get('status') or '').strip().lower() or None,
            search=(request.args.get('search') or '').strip() or None,
        ))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Invoice details are not valid.'}), 400
    return _finance_response(operations_finance.create_invoice(user_id, payload), created=True)


@app.route('/api/finance/invoices/<invoice_id>', methods=['GET', 'PATCH'])
def api_finance_invoice_detail(invoice_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    if request.method == 'GET':
        return _finance_response(operations_finance.get_invoice(user_id, invoice_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Invoice details are not valid.'}), 400
    return _finance_response(operations_finance.update_draft_invoice(user_id, invoice_id, payload))


@app.route('/api/finance/invoices/<invoice_id>/issue', methods=['POST'])
def api_finance_invoice_issue(invoice_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    result = operations_finance.issue_invoice(user_id, invoice_id, payload)
    if result and result.get('ok') and result.get('invoice'):
        try:
            operations_notifications.emit_invoice_issued_client(user_id, result['invoice'])
        except Exception:
            pass
    return _finance_response(result)


@app.route('/api/finance/invoices/<invoice_id>/void', methods=['POST'])
def api_finance_invoice_void(invoice_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _finance_response(operations_finance.void_invoice(user_id, invoice_id, payload))


@app.route('/api/finance/invoices/<invoice_id>/payments', methods=['POST'])
def api_finance_invoice_payment(invoice_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Payment details are not valid.'}), 400
    result = operations_finance.record_payment(user_id, invoice_id, payload)
    created = bool(result and result.get('ok') and not result.get('idempotent'))
    if result and result.get('ok') and result.get('invoice') and result.get('payment'):
        try:
            operations_notifications.emit_payment_client(
                user_id,
                result['invoice'],
                result['payment'].get('id'),
                reversed_flag=False,
            )
        except Exception:
            pass
    return _finance_response(result, created=created)


@app.route('/api/finance/payments/<payment_id>/reverse', methods=['POST'])
def api_finance_payment_reverse(payment_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    result = operations_finance.reverse_payment(user_id, payment_id, payload)
    if result and result.get('ok') and result.get('invoice'):
        try:
            operations_notifications.emit_payment_client(
                user_id,
                result['invoice'],
                payment_id,
                reversed_flag=True,
            )
        except Exception:
            pass
    return _finance_response(result)


@app.route('/api/finance/payouts', methods=['GET', 'POST'])
def api_finance_payouts():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    if request.method == 'GET':
        branch_id, err = _finance_branch_arg()
        if err:
            return _finance_response(err)
        driver_id = dev_postgres._parse_uuid(request.args.get('driver_id'))
        if request.args.get('driver_id') and driver_id is None:
            return jsonify({'success': False, 'message': 'Driver filter is not valid.'}), 400
        return _finance_response(operations_finance.list_payouts(
            user_id,
            branch_id=branch_id,
            status=(request.args.get('status') or '').strip().lower() or None,
            driver_id=driver_id,
        ))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Payout details are not valid.'}), 400
    return _finance_response(operations_finance.create_payout(user_id, payload), created=True)


@app.route('/api/finance/payout-sla', methods=['GET'])
def api_finance_payout_sla():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    branch_id, err = _finance_branch_arg()
    if err:
        return _finance_response(err)
    return _finance_response(operations_finance.list_payout_sla(
        user_id,
        branch_id=branch_id,
    ))


@app.route('/api/finance/payout-quote', methods=['POST'])
def api_finance_payout_quote():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Rate details are not valid.'}), 400
    return _finance_response(operations_finance.quote_payout_from_rate(user_id, payload))


@app.route('/api/operations/gps/live', methods=['GET'])
def api_operations_gps_live():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_response(operations_gps.list_live_positions(user_id))


@app.route('/api/operations/assignments/<assignment_id>/gps', methods=['GET'])
def api_operations_assignment_gps(assignment_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _operations_response(operations_gps.list_assignment_trail(user_id, assignment_id))


def _ets_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'ETS register is not available'}), 503
    if result.get('ok'):
        data = {
            key: result[key]
            for key in result
            if key not in ('ok', 'error', 'message')
        }
        return jsonify({'success': True, 'data': data}), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'ETS request could not be completed'
    return (
        jsonify(shared_api_contracts.error_payload(message, error)),
        shared_api_contracts.http_status_for_error(error),
    )


def _ets_branch_arg():
    branch = (request.args.get('branch') or '').strip()
    if not branch:
        return None, None
    branch_id = dev_postgres._parse_uuid(branch)
    if branch_id is not None:
        return branch_id, None
    maps = dev_postgres._branch_maps()
    if maps is None:
        return None, {'ok': False, 'error': 'unavailable', 'message': 'Branch directory is unavailable.'}
    by_code, _ = maps
    found = by_code.get(branch.upper())
    if found is None:
        return None, {'ok': False, 'error': 'invalid', 'message': 'Branch filter is not valid.'}
    return found['id'], None


@app.route('/api/ets/monthly', methods=['GET'])
def api_ets_monthly():
    import operations_ets_month

    user_id, denied = _operations_actor()
    if denied:
        return denied
    branch, err = _ets_branch_arg()
    if err:
        return _ets_response(err)
    return _ets_response(operations_ets_month.report(user_id, request.args.get('month'), branch))


@app.route('/api/ets/contracts/<contract_id>/months/<month>', methods=['PUT'])
def api_ets_month_entry(contract_id, month):
    import operations_ets_month

    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _ets_response(operations_ets_month.save(user_id, contract_id, month, request.get_json(silent=True)))


@app.route('/api/ets/dashboard', methods=['GET'])
def api_ets_dashboard():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    branch_id, err = _ets_branch_arg()
    if err:
        return _ets_response(err)
    return _ets_response(operations_ets.ets_dashboard(user_id, branch_id=branch_id))


@app.route('/api/ets/contracts', methods=['GET', 'POST'])
def api_ets_contracts():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    if request.method == 'GET':
        branch_id, err = _ets_branch_arg()
        if err:
            return _ets_response(err)
        company_id = dev_postgres._parse_uuid(request.args.get('company_id'))
        if request.args.get('company_id') and company_id is None:
            return jsonify({'success': False, 'message': 'Company filter is not valid.'}), 400
        return _ets_response(operations_ets.list_contracts(
            user_id,
            company_id=company_id,
            branch_id=branch_id,
            status=(request.args.get('status') or '').strip().lower() or None,
        ))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Contract details are not valid.'}), 400
    return _ets_response(operations_ets.create_contract(user_id, payload), created=True)


@app.route('/api/ets/contracts/<contract_id>', methods=['PATCH'])
def api_ets_contract_update(contract_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Contract details are not valid.'}), 400
    return _ets_response(operations_ets.update_contract(user_id, contract_id, payload))


@app.route('/api/ets/contracts/<contract_id>/generate', methods=['POST'])
def api_ets_contract_generate(contract_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    return _ets_response(operations_ets.generate_contract_trips(user_id, contract_id, payload))


@app.route('/api/ets/maintenance', methods=['GET', 'POST'])
def api_ets_maintenance():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    if request.method == 'GET':
        branch_id, err = _ets_branch_arg()
        if err:
            return _ets_response(err)
        vehicle_id = dev_postgres._parse_uuid(request.args.get('vehicle_id'))
        if request.args.get('vehicle_id') and vehicle_id is None:
            return jsonify({'success': False, 'message': 'Vehicle filter is not valid.'}), 400
        return _ets_response(operations_ets.list_maintenance(
            user_id, vehicle_id=vehicle_id, branch_id=branch_id
        ))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Maintenance details are not valid.'}), 400
    return _ets_response(operations_ets.create_maintenance(user_id, payload), created=True)


@app.route('/api/ets/companies/<company_id>/fleet', methods=['GET'])
def api_ets_company_fleet(company_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    return _ets_response(operations_ets.company_fleet(user_id, company_id))


@app.route('/api/finance/payouts/<payout_id>', methods=['PATCH'])
def api_finance_payout_update(payout_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Payout details are not valid.'}), 400
    return _finance_response(operations_finance.update_payout(user_id, payout_id, payload))


@app.route('/api/finance/expenses', methods=['GET', 'POST'])
def api_finance_expenses():
    user_id, denied = _operations_actor()
    if denied:
        return denied
    if request.method == 'GET':
        branch_id, err = _finance_branch_arg()
        if err:
            return _finance_response(err)
        return _finance_response(operations_finance.list_expenses(
            user_id,
            branch_id=branch_id,
            status=(request.args.get('status') or '').strip().lower() or None,
        ))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Expense details are not valid.'}), 400
    return _finance_response(operations_finance.create_expense(user_id, payload), created=True)


@app.route('/api/finance/expenses/<expense_id>', methods=['PATCH'])
def api_finance_expense_update(expense_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Expense details are not valid.'}), 400
    return _finance_response(operations_finance.update_expense(user_id, expense_id, payload))


@app.route('/api/finance/companies/<company_id>/settlement', methods=['GET'])
def api_finance_company_settlement(company_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    branch_id, err = _finance_branch_arg()
    if err:
        return _finance_response(err)
    return _finance_response(operations_finance.company_settlement(user_id, company_id, branch_id=branch_id))


@app.route('/api/finance/companies/<company_id>/billable-bookings', methods=['GET'])
def api_finance_billable_bookings(company_id):
    user_id, denied = _operations_actor()
    if denied:
        return denied
    branch_id, err = _finance_branch_arg()
    if err:
        return _finance_response(err)
    return _finance_response(operations_finance.list_billable_bookings(user_id, company_id, branch_id=branch_id))


def _company_owner(denied_message='Only an owner can manage companies'):
    staff = accepted_staff()
    if not staff:
        return None, (jsonify({'success': False, 'message': 'Sign in required'}), 401)
    if dev_postgres.local_development_dsn() is None:
        return None, (jsonify({'success': False, 'message': 'Company directory is not available'}), 503)
    found = dev_postgres.resolve_login_identity(staff.get('email'))
    if not found.get('ok') or found.get('role') != 'owner':
        if found.get('role') in ('staff', 'driver', 'client'):
            return None, (jsonify({'success': False, 'message': denied_message}), 403)
        return None, (jsonify({'success': False, 'message': 'Sign in required'}), 401)
    return found['id'], None


def _company_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'Company directory is not available'}), 503
    if result.get('ok'):
        payload = {'success': True}
        if 'companies' in result:
            payload['data'] = result['companies']
        elif 'clients' in result:
            payload['data'] = result['clients']
        elif 'client' in result:
            payload['data'] = result['client']
        elif 'drivers' in result:
            payload['data'] = result['drivers']
        elif 'vehicles' in result:
            payload['data'] = result['vehicles']
        else:
            payload['data'] = result.get('company')
        return jsonify(payload), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'Company request could not be completed'
    if error == 'not_found':
        return jsonify({'success': False, 'message': message if result.get('message') else 'Company not found'}), 404
    if error == 'duplicate':
        return jsonify({'success': False, 'message': message}), 409
    if error == 'in_use':
        return jsonify({'success': False, 'message': message}), 409
    if error == 'invalid':
        return jsonify({'success': False, 'message': message}), 400
    return jsonify({'success': False, 'message': 'Company request could not be completed'}), 400


@app.route('/api/companies', methods=['GET', 'POST'])
def api_companies():
    user_id, denied = _company_owner()
    if denied:
        return denied
    if request.method == 'GET':
        return _company_response(dev_postgres.list_companies(user_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Company details are not valid'}), 400
    return _company_response(dev_postgres.create_company(user_id, payload), created=True)


@app.route('/api/companies/<company_id>', methods=['GET', 'PATCH'])
def api_company_detail(company_id):
    user_id, denied = _company_owner()
    if denied:
        return denied
    if request.method == 'GET':
        return _company_response(dev_postgres.get_company(user_id, company_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Company details are not valid'}), 400
    return _company_response(dev_postgres.update_company(user_id, company_id, payload))


@app.route('/api/companies/<company_id>/branches/<code>', methods=['POST', 'DELETE'])
def api_company_branch(company_id, code):
    user_id, denied = _company_owner()
    if denied:
        return denied
    if request.method == 'POST':
        return _company_response(dev_postgres.add_company_branch(user_id, company_id, code))
    return _company_response(dev_postgres.remove_company_branch(user_id, company_id, code))


@app.route('/api/clients', methods=['POST'])
def api_clients():
    user_id, denied = _company_owner('Only an owner can manage clients')
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Client details are not valid'}), 400
    return _company_response(dev_postgres.create_client(user_id, payload), created=True)


@app.route('/api/clients/<client_id>/login-account', methods=['POST'])
def api_client_login_account(client_id):
    """Owner provisions email+password login for a linked client user."""
    user_id, denied = _company_owner('Only an owner can provision client logins')
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    result = operations_client_portal.provision_client_login(
        user_id, client_id, payload.get('password')
    )
    if result is None:
        return jsonify({'success': False, 'message': 'Client login is not available'}), 503
    if not result.get('ok'):
        return _client_api_response(result)
    return jsonify({
        'success': True,
        'data': {
            'user_id': result['user_id'],
            'company_id': result.get('company_id'),
            'created': result.get('created'),
        },
    }), 201


@app.route('/api/companies/<company_id>/clients', methods=['GET', 'POST'])
def api_company_clients(company_id):
    user_id, denied = _company_owner('Only an owner can manage clients')
    if denied:
        return denied
    if request.method == 'GET':
        return _company_response(dev_postgres.list_company_clients(user_id, company_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Choose a client to link'}), 400
    return _company_response(dev_postgres.link_company_client(user_id, company_id, payload))


@app.route('/api/companies/<company_id>/clients/<client_id>', methods=['DELETE'])
def api_company_client_link(company_id, client_id):
    user_id, denied = _company_owner('Only an owner can manage clients')
    if denied:
        return denied
    return _company_response(dev_postgres.unlink_company_client(user_id, company_id, client_id))


@app.route('/api/companies/<company_id>/drivers', methods=['GET', 'POST'])
def api_company_drivers(company_id):
    user_id, denied = _company_owner('Only an owner can link drivers to companies')
    if denied:
        return denied
    if request.method == 'GET':
        return _company_response(dev_postgres.list_company_drivers(user_id, company_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Choose a driver from the directory'}), 400
    return _company_response(
        dev_postgres.link_company_driver(user_id, company_id, payload),
        created=True,
    )


@app.route('/api/companies/<company_id>/drivers/<driver_id>', methods=['DELETE'])
def api_company_driver_link(company_id, driver_id):
    user_id, denied = _company_owner('Only an owner can link drivers to companies')
    if denied:
        return denied
    return _company_response(dev_postgres.unlink_company_driver(user_id, company_id, driver_id))


@app.route('/api/companies/<company_id>/vehicles', methods=['GET', 'POST'])
def api_company_vehicles(company_id):
    user_id, denied = _company_owner('Only an owner can link vehicles to companies')
    if denied:
        return denied
    if request.method == 'GET':
        return _company_response(dev_postgres.list_company_vehicles(user_id, company_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Choose a vehicle from the directory'}), 400
    return _company_response(
        dev_postgres.link_company_vehicle(user_id, company_id, payload),
        created=True,
    )


@app.route('/api/companies/<company_id>/vehicles/<vehicle_id>', methods=['DELETE'])
def api_company_vehicle_link(company_id, vehicle_id):
    user_id, denied = _company_owner('Only an owner can link vehicles to companies')
    if denied:
        return denied
    return _company_response(dev_postgres.unlink_company_vehicle(user_id, company_id, vehicle_id))


def _driver_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'Driver directory is not available'}), 503
    if result.get('ok'):
        payload = {'success': True}
        if 'drivers' in result:
            payload['data'] = result['drivers']
        elif 'warnings' in result:
            payload['data'] = result['warnings']
        elif 'documents' in result and 'driver' not in result:
            payload['data'] = result['documents']
        else:
            payload['data'] = result.get('driver')
        return jsonify(payload), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'Driver request could not be completed'
    if error == 'not_found':
        return jsonify({'success': False, 'message': message if result.get('message') else 'Driver not found'}), 404
    if error == 'invalid':
        return jsonify({'success': False, 'message': message}), 400
    return jsonify({'success': False, 'message': 'Driver request could not be completed'}), 400


def _driver_filters():
    branch = request.args.get('branch')
    active_raw = request.args.get('active')
    name = request.args.get('name')
    if active_raw in (None, ''):
        active = None
    elif active_raw.lower() in ('1', 'true', 'yes'):
        active = True
    elif active_raw.lower() in ('0', 'false', 'no'):
        active = False
    else:
        return None, (jsonify({'success': False, 'message': 'Active must be true or false'}), 400)
    verification = request.args.get('verification_status')
    if verification in (None, ''):
        verification = None
    elif verification not in ('unverified', 'verified', 'rejected'):
        return None, (jsonify({
            'success': False,
            'message': 'Verification status must be unverified, verified, or rejected',
        }), 400)
    return {
        'branch_code': branch,
        'active': active,
        'name': name,
        'verification_status': verification,
    }, None


@app.route('/api/drivers', methods=['GET', 'POST'])
def api_drivers():
    user_id, denied = _company_owner('Only an owner can manage drivers')
    if denied:
        return denied
    if request.method == 'GET':
        filters, invalid = _driver_filters()
        if invalid:
            return invalid
        return _driver_response(dev_postgres.list_drivers(user_id, **filters))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Driver details are not valid'}), 400
    return _driver_response(dev_postgres.create_driver(user_id, payload), created=True)


@app.route('/api/drivers/<driver_id>/login-account', methods=['POST'])
def api_driver_login_account(driver_id):
    """Owner provisions a phone+password login linked to the driver row."""
    user_id, denied = _company_owner('Only an owner can provision driver logins')
    if denied:
        return denied
    payload = request.get_json(silent=True) or {}
    result = operations_driver_app.provision_driver_login(
        user_id, driver_id, payload.get('password')
    )
    if result is None:
        return jsonify({'success': False, 'message': 'Driver login is not available'}), 503
    if not result.get('ok'):
        return _driver_api_response(result)
    return jsonify({
        'success': True,
        'data': {'user_id': result['user_id'], 'created': result['created']},
    }), (201 if result.get('created') else 200)


@app.route('/api/drivers/<driver_id>', methods=['GET', 'PATCH'])
def api_driver_detail(driver_id):
    user_id, denied = _company_owner('Only an owner can manage drivers')
    if denied:
        return denied
    if request.method == 'GET':
        return _driver_response(dev_postgres.get_driver(user_id, driver_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Driver details are not valid'}), 400
    return _driver_response(dev_postgres.update_driver(user_id, driver_id, payload))


@app.route('/api/drivers/<driver_id>/reviews', methods=['POST'])
def api_driver_review(driver_id):
    user_id, denied = _company_owner('Only an owner can review drivers')
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Review details are not valid'}), 400
    return _driver_response(dev_postgres.review_driver(user_id, driver_id, payload))


@app.route('/api/drivers/<driver_id>/resubmissions', methods=['POST'])
def api_driver_resubmission(driver_id):
    user_id, denied = _company_owner('Only an owner can resubmit drivers')
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Resubmission details are not valid'}), 400
    return _driver_response(dev_postgres.resubmit_driver(user_id, driver_id, payload))


@app.route('/api/drivers/<driver_id>/active', methods=['POST'])
def api_driver_active(driver_id):
    user_id, denied = _company_owner('Only an owner can suspend or restore drivers')
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Active must be true or false'}), 400
    return _driver_response(dev_postgres.set_driver_active(user_id, driver_id, payload))


@app.route('/api/driver-duplicate-warnings', methods=['GET'])
def api_driver_duplicate_warnings():
    user_id, denied = _company_owner('Only an owner can review duplicate drivers')
    if denied:
        return denied
    return _driver_response(dev_postgres.list_duplicate_warnings(user_id))


@app.route('/api/drivers/<driver_id>/documents', methods=['GET', 'POST'])
def api_driver_documents(driver_id):
    user_id, denied = _company_owner('Only an owner can manage driver documents')
    if denied:
        return denied
    if request.method == 'GET':
        return _driver_response(dev_postgres.list_driver_documents(user_id, driver_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Document details are not valid.'}), 400
    return _driver_response(
        dev_postgres.add_driver_document(user_id, driver_id, payload),
        created=True,
    )


@app.route('/api/drivers/<driver_id>/documents/<document_id>', methods=['PATCH', 'DELETE'])
def api_driver_document(driver_id, document_id):
    user_id, denied = _company_owner('Only an owner can manage driver documents')
    if denied:
        return denied
    if request.method == 'DELETE':
        return _driver_response(dev_postgres.delete_driver_document(user_id, driver_id, document_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Document details are not valid.'}), 400
    return _driver_response(
        dev_postgres.update_driver_document(user_id, driver_id, document_id, payload)
    )


def _vehicle_response(result, created=False):
    if result is None:
        return jsonify({'success': False, 'message': 'Vehicle directory is not available'}), 503
    if result.get('ok'):
        payload = {'success': True}
        if 'vehicles' in result:
            payload['data'] = result['vehicles']
        else:
            payload['data'] = result.get('vehicle')
        return jsonify(payload), (201 if created else 200)
    error = result.get('error')
    message = result.get('message') or 'Vehicle request could not be completed'
    if error == 'not_found':
        return jsonify({'success': False, 'message': message if result.get('message') else 'Vehicle not found'}), 404
    if error == 'duplicate':
        return jsonify({'success': False, 'message': message}), 409
    if error == 'in_use':
        return jsonify({'success': False, 'message': message}), 409
    if error == 'invalid':
        return jsonify({'success': False, 'message': message}), 400
    return jsonify({'success': False, 'message': 'Vehicle request could not be completed'}), 400


def _vehicle_filters():
    branch = request.args.get('branch')
    status = request.args.get('status')
    registration = request.args.get('registration')
    if status in (None, ''):
        status = None
    elif status.strip().lower() not in ('active', 'inactive'):
        return None, (jsonify({'success': False, 'message': 'Status must be active or inactive'}), 400)
    else:
        status = status.strip().lower()
    return {'branch_code': branch, 'status': status, 'registration': registration}, None


@app.route('/api/vehicles', methods=['GET', 'POST'])
def api_vehicles():
    user_id, denied = _company_owner('Only an owner can manage vehicles')
    if denied:
        return denied
    if request.method == 'GET':
        filters, invalid = _vehicle_filters()
        if invalid:
            return invalid
        return _vehicle_response(dev_postgres.list_vehicles(user_id, **filters))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Vehicle details are not valid'}), 400
    return _vehicle_response(dev_postgres.create_vehicle(user_id, payload), created=True)


@app.route('/api/vehicles/<vehicle_id>', methods=['GET', 'PATCH'])
def api_vehicle_detail(vehicle_id):
    user_id, denied = _company_owner('Only an owner can manage vehicles')
    if denied:
        return denied
    if request.method == 'GET':
        return _vehicle_response(dev_postgres.get_vehicle(user_id, vehicle_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Vehicle details are not valid'}), 400
    return _vehicle_response(dev_postgres.update_vehicle(user_id, vehicle_id, payload))


@app.route('/api/vehicles/<vehicle_id>/documents', methods=['POST'])
def api_vehicle_documents(vehicle_id):
    user_id, denied = _company_owner('Only an owner can manage vehicles')
    if denied:
        return denied
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Document details are not valid'}), 400
    return _vehicle_response(dev_postgres.add_vehicle_document(user_id, vehicle_id, payload), created=True)


@app.route('/api/vehicles/<vehicle_id>/documents/<document_id>', methods=['PATCH', 'DELETE'])
def api_vehicle_document(vehicle_id, document_id):
    user_id, denied = _company_owner('Only an owner can manage vehicles')
    if denied:
        return denied
    if request.method == 'DELETE':
        return _vehicle_response(dev_postgres.delete_vehicle_document(user_id, vehicle_id, document_id))
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'success': False, 'message': 'Document details are not valid'}), 400
    return _vehicle_response(dev_postgres.update_vehicle_document(user_id, vehicle_id, document_id, payload))


@app.errorhandler(Exception)
def json_api_errors(exc):
    if isinstance(exc, HTTPException):
        if request.path.startswith('/api/v1'):
            return jsonify({'success': False, 'message': exc.description or exc.name}), exc.code or 500
        return exc.get_response()
    if request.path.startswith('/api/v1'):
        return jsonify({'success': False, 'message': str(exc)}), 500
    raise exc


@app.route('/favicon.ico')
def favicon():
    return send_from_directory(os.path.join(app.static_folder, 'images'), 'logo.png', mimetype='image/png')


@app.before_request
def protect_rac_api():
    if not request.path.startswith('/api/v1'):
        return None
    if request.method == 'OPTIONS':
        return jsonify({'success': True})
    if request.path.startswith('/api/v1/bookings/ingest'):
        from rac_api import ingest_gate
        return ingest_gate()
    if request.path == '/api/v1/auth/login':
        return None
    if not is_staff_request():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    return None


def send_inquiry_email(data):
    """Sends email asynchronously, fallback to file logging if SMTP not configured."""
    subject, html_content = inquiry_email.render_inquiry_email(data)
    
    smtp_server = os.environ.get('SMTP_SERVER')
    smtp_port = os.environ.get('SMTP_PORT')
    smtp_user = os.environ.get('SMTP_USER')
    smtp_password = os.environ.get('SMTP_PASSWORD')
    
    receiver = os.environ.get('RECEIVER_EMAIL', 'shreemaruthitravels5999@gmail.com')
    
    if not all([smtp_server, smtp_port, smtp_user, smtp_password]):
        log_file = os.path.join(base_dir, 'emails_sent.log')
        timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        log_entry = f"========================================\n" \
                    f"TIMESTAMP: {timestamp}\n" \
                    f"SUBJECT: {subject}\n" \
                    f"TO: {receiver}\n" \
                    f"----------------------------------------\n" \
                    f"HTML CONTENT:\n{html_content}\n" \
                    f"========================================\n\n"
        try:
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(log_entry)
            print(f"[EMAIL DEV FALLBACK] Logged sent mail to {log_file}")
        except Exception as err:
            print(f"[EMAIL DEV FALLBACK] Failed to write to {log_file}: {str(err)}")
        return
        
    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = subject
        msg['From'] = smtp_user
        msg['To'] = receiver
        
        part_html = MIMEText(html_content, 'html')
        msg.attach(part_html)
        
        port_num = int(smtp_port)
        if port_num == 465:
            server = smtplib.SMTP_SSL(smtp_server, port_num)
        else:
            server = smtplib.SMTP(smtp_server, port_num)
            server.starttls()
            
        server.login(smtp_user, smtp_password)
        server.sendmail(smtp_user, receiver, msg.as_string())
        server.quit()
        print(f"[SMTP EMAIL] Successfully sent alert email to {receiver}")
    except Exception as smtp_err:
        print(f"[SMTP EMAIL ERROR] Failed to send email via SMTP: {str(smtp_err)}")
        log_file = os.path.join(base_dir, 'emails_sent.log')
        backup_timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        log_entry = f"========================================\n" \
                    f"TIMESTAMP: {backup_timestamp} (SMTP SEND ERROR: {str(smtp_err)})\n" \
                    f"SUBJECT: {subject}\n" \
                    f"TO: {receiver}\n" \
                    f"----------------------------------------\n" \
                    f"HTML CONTENT:\n{html_content}\n" \
                    f"========================================\n\n"
        try:
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(log_entry)
        except Exception as err:
            print(f"Failed to log email fallback: {str(err)}")


def get_db_connection():
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    # Create inquiries table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS inquiries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL,
            phone TEXT NOT NULL,
            company TEXT,
            service_type TEXT NOT NULL,
            employee_count INTEGER DEFAULT 0,
            details TEXT,
            status TEXT DEFAULT 'Pending',
            created_at TEXT NOT NULL
        )
    ''')
    # Create chat_logs table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS chat_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            user_message TEXT,
            bot_response TEXT,
            created_at TEXT NOT NULL
        )
    ''')
    # Create cabs table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cabs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            reg_number TEXT UNIQUE NOT NULL,
            model TEXT NOT NULL,
            capacity INTEGER NOT NULL,
            fuel_type TEXT NOT NULL,
            status TEXT DEFAULT 'Active',
            is_ev INTEGER DEFAULT 0,
            battery_capacity TEXT,
            charge_status INTEGER,
            range_km INTEGER
        )
    ''')
    # Create cab_documents table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS cab_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cab_id INTEGER NOT NULL,
            doc_type TEXT NOT NULL,
            doc_number TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            FOREIGN KEY(cab_id) REFERENCES cabs(id) ON DELETE CASCADE
        )
    ''')
    # Create drivers table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS drivers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            license_number TEXT UNIQUE NOT NULL,
            license_expiry TEXT NOT NULL,
            status TEXT DEFAULT 'Active',
            assigned_cab_id INTEGER,
            FOREIGN KEY(assigned_cab_id) REFERENCES cabs(id) ON DELETE SET NULL
        )
    ''')
    # Create companies table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            contact_person TEXT,
            contact_email TEXT,
            contact_phone TEXT,
            address TEXT
        )
    ''')
    # Create company_cabs table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS company_cabs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            cab_id INTEGER NOT NULL,
            driver_id INTEGER NOT NULL,
            FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE CASCADE,
            FOREIGN KEY(cab_id) REFERENCES cabs(id) ON DELETE CASCADE,
            FOREIGN KEY(driver_id) REFERENCES drivers(id) ON DELETE CASCADE
        )
    ''')
    
    # Create trips table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS trips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cab_id INTEGER NOT NULL,
            driver_id INTEGER NOT NULL,
            company_id INTEGER NOT NULL,
            route_name TEXT NOT NULL,
            status TEXT DEFAULT 'Scheduled',
            progress REAL DEFAULT 0.0,
            speed INTEGER DEFAULT 0,
            eta TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(cab_id) REFERENCES cabs(id) ON DELETE CASCADE,
            FOREIGN KEY(driver_id) REFERENCES drivers(id) ON DELETE CASCADE,
            FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE CASCADE
        )
    ''')
    
    # Create trip_passengers table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS trip_passengers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            stop_name TEXT NOT NULL,
            status TEXT DEFAULT 'Pending',
            FOREIGN KEY(trip_id) REFERENCES trips(id) ON DELETE CASCADE
        )
    ''')
    
    # Create safety_alerts table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS safety_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_id INTEGER NOT NULL,
            alert_type TEXT NOT NULL,
            details TEXT NOT NULL,
            status TEXT DEFAULT 'Active',
            created_at TEXT NOT NULL,
            FOREIGN KEY(trip_id) REFERENCES trips(id) ON DELETE CASCADE
        )
    ''')
    
    # Seed cabs if empty
    cursor.execute('SELECT COUNT(*) FROM cabs')
    if cursor.fetchone()[0] == 0:
        cabs_data = [
            ("KA-05-MB-2041", "Toyota Innova Crysta", 7, "Diesel", "Active", 0, None, None, None),
            ("KA-03-EX-9988", "Tata Tigor EV", 4, "EV", "Active", 1, "26 kWh", 82, 170),
            ("KA-01-EE-5412", "BYD e6 EV", 5, "EV", "Active", 1, "71.7 kWh", 95, 410),
            ("KA-04-MM-1024", "Maruti Suzuki Dzire", 4, "Petrol", "Maintenance", 0, None, None, None),
            ("KA-02-TT-4455", "Force Urbania TT", 17, "Diesel", "Active", 0, None, None, None)
        ]
        cursor.executemany('''
            INSERT INTO cabs (reg_number, model, capacity, fuel_type, status, is_ev, battery_capacity, charge_status, range_km)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', cabs_data)
        
        # Seed documents for some of the cabs
        cursor.execute("SELECT id, reg_number FROM cabs")
        cab_ids = {row['reg_number']: row['id'] for row in cursor.fetchall()}
        
        docs_data = [
            (cab_ids["KA-05-MB-2041"], "Insurance", "INS-8849201", "2027-04-15"),
            (cab_ids["KA-05-MB-2041"], "Permit", "PMT-002934", "2026-07-10"),
            (cab_ids["KA-03-EX-9988"], "Insurance", "INS-7729103", "2026-05-10"),
            (cab_ids["KA-03-EX-9988"], "Fitness", "FIT-112204", "2027-01-20"),
            (cab_ids["KA-01-EE-5412"], "Insurance", "INS-6612904", "2026-12-05"),
            (cab_ids["KA-04-MM-1024"], "Road Tax", "TAX-445520", "2026-06-01")
        ]
        cursor.executemany('''
            INSERT INTO cab_documents (cab_id, doc_type, doc_number, expiry_date)
            VALUES (?, ?, ?, ?)
        ''', docs_data)
        
        # Seed drivers
        drivers_data = [
            ("Ramesh Kumar", "+91 9845012345", "DL-KA052021008", "2028-10-12", "Active", cab_ids["KA-05-MB-2041"]),
            ("Suresh Gowda", "+91 9900112233", "DL-KA032019941", "2026-07-05", "Active", cab_ids["KA-03-EX-9988"]),
            ("Anand Shekar", "+91 8877665544", "DL-KA012022093", "2029-01-15", "Active", cab_ids["KA-01-EE-5412"]),
            ("Manjunath V.", "+91 7766554433", "DL-KA042018221", "2026-04-20", "Active", cab_ids["KA-04-MM-1024"]),
            ("Harish K.", "+91 9123456789", "DL-KA022020492", "2027-08-30", "Active", cab_ids["KA-02-TT-4455"])
        ]
        cursor.executemany('''
            INSERT INTO drivers (name, phone, license_number, license_expiry, status, assigned_cab_id)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', drivers_data)
        
        # Seed companies
        companies_data = [
            ("Amazon Bangalore", "Priya Nair", "priya.nair@amazon.com", "+91 8041002000", "Amazon Development Centre, Mahadevapura, Bangalore"),
            ("TCS Whitefield", "Kiran Shah", "kiran.shah@tcs.com", "+91 8067823900", "TCS Vydehi RC, Whitefield, Bangalore"),
            ("Optum Bellandur", "Sanjay Rao", "sanjay.rao@optum.com", "+91 8049301030", "Eco Space, Bellandur, Bangalore")
        ]
        cursor.executemany('''
            INSERT INTO companies (name, contact_person, contact_email, contact_phone, address)
            VALUES (?, ?, ?, ?, ?)
        ''', companies_data)
        
        # Get company IDs
        cursor.execute("SELECT id, name FROM companies")
        company_ids = {row['name']: row['id'] for row in cursor.fetchall()}
        
        # Get driver IDs
        cursor.execute("SELECT id, name FROM drivers")
        driver_ids = {row['name']: row['id'] for row in cursor.fetchall()}
        
        # Seed assignments
        assignments_data = [
            (company_ids["Amazon Bangalore"], cab_ids["KA-05-MB-2041"], driver_ids["Ramesh Kumar"]),
            (company_ids["Amazon Bangalore"], cab_ids["KA-03-EX-9988"], driver_ids["Suresh Gowda"]),
            (company_ids["TCS Whitefield"], cab_ids["KA-01-EE-5412"], driver_ids["Anand Shekar"]),
            (company_ids["Optum Bellandur"], cab_ids["KA-02-TT-4455"], driver_ids["Harish K."])
        ]
        cursor.executemany('''
            INSERT INTO company_cabs (company_id, cab_id, driver_id)
            VALUES (?, ?, ?)
        ''', assignments_data)

    conn.commit()
    conn.close()


# Ensure DB exists
init_db()

FLEET_IMAGES = {
    'Maruti Suzuki Dzire': 'images/dzire_sedan.png',
    'Toyota Innova Crysta': 'images/innova_crysta.png',
    'Toyota Innova Hycross': 'images/executive_suv.png',
    'Maruti Suzuki Ertiga': 'images/standard_hatchback.png',
    'Tata Tigor EV': 'images/tigor_ev.png',
    'BYD e6 EV': 'images/premium_sedan.png',
    'Force Urbania TT': 'images/urbania_tt.png',
}

# Owner-confirmed owned fleet for public capacity (not the sample SQLite seed).
OWNED_FLEET_SHOWCASE = [
    {
        'model': 'Sedan',
        'owned': 280,
        'plus': True,
        'capacity': 4,
        'fuel_type': 'Petrol / Diesel',
        'status': 'Active',
        'tagline': 'Daily staff sedans',
        'image': 'images/dzire_sedan.png',
    },
    {
        'model': 'EV sedan',
        'owned': 60,
        'plus': True,
        'capacity': 4,
        'fuel_type': 'EV',
        'status': 'Active',
        'tagline': 'Electric commute cars',
        'image': 'images/tigor_ev.png',
    },
    {
        'model': 'SUV Ertiga',
        'owned': 150,
        'plus': False,
        'capacity': 6,
        'fuel_type': 'Petrol',
        'status': 'Active',
        'tagline': 'Team and guest MPV',
        'image': 'images/standard_hatchback.png',
    },
    {
        'model': 'Innova Crysta',
        'owned': 50,
        'plus': False,
        'capacity': 7,
        'fuel_type': 'Diesel',
        'status': 'Active',
        'tagline': 'Executive MPV',
        'image': 'images/innova_crysta.png',
    },
    {
        'model': 'Tempo Traveller',
        'owned': 30,
        'plus': False,
        'capacity': 12,
        'fuel_type': 'Diesel',
        'status': 'Active',
        'tagline': 'Group staff movement',
        'image': 'images/tempo_traveller.png',
    },
]

PUBLIC_OFFICES = [
    {
        'city': 'Bangalore',
        'role': 'Corporate office',
        'address': (
            'No. 374 / 374C, 1st Floor, 4th Cross, 9th Main, 1st Stage, Gubbalala '
            '(near Pride Apartment, Jayanagar Housing Society Layout), Uttarahalli Hobli, '
            'Bangalore, Karnataka 560061'
        ),
    },
    {
        'city': 'Hyderabad',
        'role': 'Pan India office',
        'address': 'Sri Sai Apartment, Asmangadh, SBH Colony, New Malakpet, Hyderabad, Telangana 500036',
    },
    {
        'city': 'Pune',
        'role': 'Pan India office',
        'address': 'Lake city, Shinde Road, Vayusena Nagar, Lohegaon, Pune, Maharashtra 411047',
    },
    {
        'city': 'Chennai',
        'role': 'Pan India office',
        'address': '190-192 Hamid Complex, 3rd Floor, Anna Salai, Chennai, Tamil Nadu 600006',
    },
]


def owned_fleet():
    """Public owned-fleet capacity cards for the website."""
    return [dict(card) for card in OWNED_FLEET_SHOWCASE]


def public_offices():
    """Corporate and Pan India office addresses for the public website."""
    return [dict(office) for office in PUBLIC_OFFICES]


def owned_fleet_totals():
    cards = owned_fleet()
    total = sum(int(card.get('owned') or 0) for card in cards)
    ev = sum(int(card.get('owned') or 0) for card in cards if 'EV' in (card.get('fuel_type') or '').upper())
    innova = sum(
        int(card.get('owned') or 0)
        for card in cards
        if 'INNOVA' in (card.get('model') or '').upper()
    )
    sedan = sum(
        int(card.get('owned') or 0)
        for card in cards
        if (card.get('model') or '') == 'Sedan'
    )
    return {
        'cabs': total,
        'cabs_plus': True,
        'ev': ev,
        'ev_plus': True,
        'innova': innova,
        'sedan': sedan,
        'models': len(cards),
        'offices': len(PUBLIC_OFFICES),
    }


def load_rac_public_insights():
    """Aggregated Jan–Nov 2026 duty-sheet stats for the public website."""
    path = os.path.join(base_dir, 'data', 'rac_public_insights.json')
    try:
        with open(path, encoding='utf-8') as handle:
            import json

            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(data, dict) or not data.get('totals'):
        return None
    totals = data.get('totals') or {}
    monthly = [row for row in (data.get('monthly') or []) if isinstance(row, dict)]
    max_trips = max((int(row.get('trips') or 0) for row in monthly), default=1) or 1
    for row in monthly:
        trips = int(row.get('trips') or 0)
        row['bar_pct'] = max(4, int(round(100.0 * trips / max_trips))) if trips else 0
    cab_mix = [row for row in (data.get('cab_mix') or []) if isinstance(row, dict)]
    cab_total = sum(int(row.get('count') or 0) for row in cab_mix) or 1
    for row in cab_mix:
        count = int(row.get('count') or 0)
        row['pct'] = int(round(100.0 * count / cab_total))
    areas = [row for row in (data.get('top_start_areas') or []) if isinstance(row, dict)]
    area_total = sum(int(row.get('count') or 0) for row in areas) or 1
    for row in areas:
        count = int(row.get('count') or 0)
        row['pct'] = max(6, int(round(100.0 * count / area_total)))
    data['monthly'] = monthly
    data['cab_mix'] = cab_mix
    data['top_start_areas'] = areas
    # Public display helpers (rounded, no raw ledger dump).
    trips = int(totals.get('trips') or 0)
    km = int(totals.get('km') or 0)
    revenue = int(totals.get('revenue_inr') or 0)
    data['display'] = {
        'trips': trips,
        'km_lakh': round(km / 100000.0, 1) if km else 0,
        'revenue_cr': round(revenue / 10000000.0, 1) if revenue else 0,
        'avg_km': totals.get('avg_km_per_trip') or 0,
        'peak_month': totals.get('peak_month') or '',
        'peak_month_trips': int(totals.get('peak_month_trips') or 0),
    }
    return data


def load_ets_public_insights():
    """Aggregated employee-transport stats for the public website."""
    path = os.path.join(base_dir, 'data', 'ets_public_insights.json')
    try:
        with open(path, encoding='utf-8') as handle:
            import json

            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(data, dict) or not data.get('totals'):
        return None
    totals = data.get('totals') or {}

    def with_bars(rows, value_key):
        rows = [row for row in (rows or []) if isinstance(row, dict)]
        peak = max((int(row.get(value_key) or 0) for row in rows), default=1) or 1
        for row in rows:
            value = int(row.get(value_key) or 0)
            row['bar_pct'] = max(4, int(round(100.0 * value / peak))) if value else 0
        return rows

    data['amazon_monthly_2026'] = with_bars(data.get('amazon_monthly_2026'), 'vehicles')
    data['parexel_monthly'] = with_bars(data.get('parexel_monthly'), 'trips')
    cab_mix = [row for row in (data.get('amazon_cab_mix') or []) if isinstance(row, dict)]
    cab_total = sum(int(row.get('count') or 0) for row in cab_mix) or 1
    for row in cab_mix:
        count = int(row.get('count') or 0)
        row['pct'] = int(round(100.0 * count / cab_total))
    campuses = [row for row in (data.get('amazon_campuses') or []) if isinstance(row, dict)]
    campus_total = sum(int(row.get('count') or 0) for row in campuses) or 1
    for row in campuses:
        count = int(row.get('count') or 0)
        row['pct'] = max(6, int(round(100.0 * count / campus_total)))
    data['amazon_cab_mix'] = cab_mix
    data['amazon_campuses'] = campuses
    data['clients'] = [row for row in (data.get('clients') or []) if isinstance(row, dict)]
    data['display'] = {
        'accounts': int(totals.get('corporate_accounts') or 0),
        'amazon_vehicle_months': int(totals.get('amazon_vehicle_months') or 0),
        'amazon_working_days': int(totals.get('amazon_working_days') or 0),
        'amazon_months': int(totals.get('amazon_months') or 0),
        'amazon_vehicles': int(totals.get('amazon_vehicles') or 0),
        'amazon_peak_month': totals.get('amazon_peak_month') or '',
        'amazon_peak_vehicles': int(totals.get('amazon_peak_vehicles') or 0),
        'parexel_trips': int(totals.get('parexel_trips') or 0),
        'parexel_escort_trips': int(totals.get('parexel_escort_trips') or 0),
        'parexel_vehicles': int(totals.get('parexel_vehicles') or 0),
        'tcs_km': int(totals.get('tcs_km') or 0),
        'tcs_vehicles': int(totals.get('tcs_vehicles') or 0),
        'tcs_rate_inr': int(totals.get('tcs_rate_inr') or 15),
        'ets_vehicles': int(totals.get('ets_vehicles') or 0),
    }
    return data


@app.context_processor
def inject_fleet_cards():
    try:
        cards = owned_fleet()
        fleet_totals = owned_fleet_totals()
        offices = public_offices()
    except Exception:
        cards = []
        fleet_totals = {
            'cabs': 0,
            'cabs_plus': False,
            'ev': 0,
            'ev_plus': False,
            'innova': 0,
            'sedan': 0,
            'models': 0,
            'offices': 0,
        }
        offices = []
    try:
        rac_insights = load_rac_public_insights()
    except Exception:
        rac_insights = None
    try:
        ets_insights = load_ets_public_insights()
    except Exception:
        ets_insights = None
    return {
        'fleet_cards': cards,
        'fleet_totals': fleet_totals,
        'offices': offices,
        'rac_insights': rac_insights,
        'ets_insights': ets_insights,
    }


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/admin')
def admin():
    return render_template('admin.html')


@app.route('/services')
def services():
    return render_template('services.html')


@app.route('/fleet')
def fleet():
    return render_template('fleet.html')


@app.route('/about')
def about():
    return render_template('about.html')


@app.route('/contact')
def contact():
    return render_template('contact.html')


@app.route('/robots.txt')
def robots_txt():
    body = (
        'User-agent: *\n'
        'Allow: /\n'
        'Disallow: /admin\n'
        'Disallow: /api/\n'
        '\n'
        'Sitemap: https://www.shreemaruthitravels.com/sitemap.xml\n'
    )
    return Response(body, mimetype='text/plain')


@app.route('/sitemap.xml')
def sitemap_xml():
    base = os.environ.get('PUBLIC_SITE_URL') or 'https://www.shreemaruthitravels.com'
    pages = ['/', '/services', '/fleet', '/about', '/contact']
    urls = ''.join(
        f'<url><loc>{base}{path}</loc><changefreq>weekly</changefreq></url>'
        for path in pages
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f'{urls}'
        '</urlset>'
    )
    return Response(xml, mimetype='application/xml')


@app.route('/api/places-autocomplete', methods=['GET'])
def places_autocomplete():
    import urllib.request
    import urllib.parse
    import json
    
    query = request.args.get('q', '').strip()
    if not query or len(query) < 3:
        return jsonify([])
    
    # Query OpenStreetMap Nominatim API for India (restrict to countrycodes=in)
    encoded_query = urllib.parse.quote(query)
    url = f"https://nominatim.openstreetmap.org/search?format=json&q={encoded_query}&countrycodes=in&limit=5"
    
    try:
        req = urllib.request.Request(
            url,
            headers={
                'User-Agent': 'ShreeMaruthiTravelsWebsite/1.0 (shreemaruthitravels5999@gmail.com)'
            }
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode('utf-8'))
            results = []
            for item in data:
                results.append({
                    "display_name": item.get('display_name', ''),
                    "lat": item.get('lat'),
                    "lon": item.get('lon')
                })
            return jsonify(results)
    except Exception as e:
        print(f"[AUTOCOMPLETE ERROR] Failed to query Nominatim: {str(e)}")
        # Fallback to predefined key locations in Bangalore for reliability
        mock_places = [
            "Gubbalala, Jayanagar Housing Society Layout, Bangalore",
            "Whitefield, Bangalore, Karnataka",
            "Electronic City, Bangalore, Karnataka",
            "Kempegowda International Airport (BLR), Devanahalli, Bangalore",
            "Majestic (Kempegowda Bus Station), Bangalore",
            "Indiranagar, Bangalore, Karnataka",
            "Koramangala, Bangalore, Karnataka",
            "Hebbal, Bangalore, Karnataka",
            "Outer Ring Road, Bellandur, Bangalore",
            "Silk Board Junction, Hosur Road, Bangalore",
            "Yelahanka, Bangalore, Karnataka",
            "Jayanagar, Bangalore, Karnataka",
            "JP Nagar, Bangalore, Karnataka",
            "BTM Layout, Bangalore, Karnataka",
            "HSR Layout, Bangalore, Karnataka",
            "Marathahalli, Bangalore, Karnataka",
            "Yeshwanthpur, Bangalore, Karnataka",
            "Rajajinagar, Bangalore, Karnataka",
            "Malleshwaram, Bangalore, Karnataka",
            "Bannerghatta Road, Bangalore, Karnataka"
        ]
        filtered = [p for p in mock_places if query.lower() in p.lower()]
        return jsonify([{"display_name": p, "lat": "0", "lon": "0"} for p in filtered])


# --- REST APIs ---

@app.route('/api/inquiries', methods=['POST'])
def create_inquiry():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "No input data provided"}), 400

        name = data.get('name')
        email = data.get('email')
        phone = data.get('phone')
        service_type = data.get('service_type')
        company = data.get('company', '')
        employee_count = data.get('employee_count', 0)
        details = data.get('details', '')

        if any(not isinstance(value, str) for value in (name, email, phone, service_type)):
            return jsonify({"error": "Inquiry contact details are not valid"}), 400
        if not isinstance(company, str) or not isinstance(details, str):
            return jsonify({"error": "Inquiry details are not valid"}), 400

        name = name.strip()
        email = email.strip()
        phone = phone.strip()
        service_type = service_type.strip()
        company = company.strip()
        details = details.strip()

        if not all([name, email, phone, service_type]):
            return jsonify({"error": "Missing required fields (name, email, phone, service_type)"}), 400
        if (
            len(name) > 120 or len(email) > 254 or len(phone) > 32
            or len(service_type) > 80 or len(company) > 160 or len(details) > 4000
        ):
            return jsonify({"error": "Inquiry details are too long"}), 400

        conn = get_db_connection()
        cursor = conn.cursor()
        created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        cursor.execute('''
            INSERT INTO inquiries (name, email, phone, company, service_type, employee_count, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (name, email, phone, company, service_type, employee_count, details, created_at))

        conn.commit()
        conn.close()

        # Build inquiry data dict for notifications
        inquiry_data = {
            "name": name,
            "company": company,
            "email": email,
            "phone": phone,
            "service_type": service_type,
            "employee_count": employee_count,
            "details": details
        }

        # Push to Zoho Sheet asynchronously
        if append_inquiry_to_sheet:
            threading.Thread(
                target=append_inquiry_to_sheet,
                args=(inquiry_data,)
            ).start()

        # Trigger email notification asynchronously
        threading.Thread(target=send_inquiry_email, args=(inquiry_data,)).start()

        return jsonify({"message": "Inquiry submitted successfully", "status": "success"}), 201
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/admin/login', methods=['POST'])
def admin_login():
    return jsonify({
        "authenticated": False,
        "error": "PIN login is removed. Sign in with an approved SMT Gmail.",
    }), 410


def _mobile_local_login_enabled():
    """Opt-in for LAN/device local staff login when Google is not configured.

    Web local login remains loopback-only. Mobile may set SMT_MOBILE_LOCAL_LOGIN=yes
    for authorized allowlist emails on a trusted LAN. Never enable in production
    with Google disabled without owner approval.
    """
    flag = (os.environ.get('SMT_MOBILE_LOCAL_LOGIN') or '').strip().lower()
    return flag in ('1', 'yes', 'true')


def _staff_session_payload(staff, token=None):
    body = {
        'success': True,
        'authenticated': True,
        'email': staff.get('email'),
        'role': staff.get('role'),
        'can_od': staff_auth.can_od(staff),
        'google_login': staff_auth.google_configured(),
        'mode': 'supervisor',
    }
    if token:
        body['token'] = token
    return body


def _issue_staff_mobile_session(email):
    email = (email or '').strip().lower()
    if email not in staff_auth.staff_emails():
        return None, ({'success': False, 'message': 'That Gmail is not on the SMT staff list.'}, 403)
    if _local_identity_rejected(email):
        return None, ({'success': False, 'message': 'Could not start a staff session for that identity.'}, 403)
    token = staff_auth.issue_token(email)
    if not token:
        return None, ({'success': False, 'message': 'Could not start a staff session.'}, 403)
    staff = staff_auth.read_token(token)
    if not staff:
        return None, ({'success': False, 'message': 'Could not start a staff session.'}, 403)
    return _staff_session_payload(staff, token=token), None


@app.route('/api/admin/mobile/login-options', methods=['GET'])
def api_admin_mobile_login_options():
    """Public discovery for SMT Mobile supervisor sign-in (no secrets)."""
    google = staff_auth.google_configured()
    local_ok = (not google) and (_is_loopback() or _mobile_local_login_enabled())
    payload = {
        'success': True,
        'google_login': google,
        'local_login': local_ok,
        'message': (
            'Choose an approved SMT staff account.'
            if local_ok
            else (
                'Use Google Sign-In with an approved SMT Gmail.'
                if google
                else 'Supervisor mobile login is not configured on this host.'
            )
        ),
    }
    if local_ok:
        payload['local_staff'] = sorted(staff_auth.staff_emails())
    return jsonify(payload)


@app.route('/api/admin/mobile/local-login', methods=['POST'])
def api_admin_mobile_local_login():
    """JSON staff session for SMT Mobile when Google is not configured.

    Mirrors /admin/local-login allowlist + identity checks. Returns a Bearer token
    (staff_auth already accepts Authorization: Bearer). Does not create accounts.
    """
    if staff_auth.google_configured():
        return jsonify({
            'success': False,
            'message': 'Local staff sign-in is disabled while Google Sign-In is configured.',
        }), 403
    if not (_is_loopback() or _mobile_local_login_enabled()):
        return jsonify({
            'success': False,
            'message': (
                'Local staff sign-in is only available on loopback, or when '
                'SMT_MOBILE_LOCAL_LOGIN=yes is set for trusted LAN testing.'
            ),
        }), 403
    payload = request.get_json(silent=True) or {}
    email = (payload.get('email') or '').strip().lower()
    session, error = _issue_staff_mobile_session(email)
    if error:
        body, status = error
        return jsonify(body), status
    return jsonify(session)


@app.route('/api/admin/mobile/google', methods=['POST'])
def api_admin_mobile_google():
    """Exchange a Google ID token for a staff Bearer session (allowlist only)."""
    if not staff_auth.google_configured():
        return jsonify({
            'success': False,
            'message': 'Google Sign-In is not configured on this host.',
        }), 503
    payload = request.get_json(silent=True) or {}
    id_token = (payload.get('id_token') or payload.get('credential') or '').strip()
    if not id_token:
        return jsonify({'success': False, 'message': 'Google ID token is required.'}), 400
    try:
        import requests as _requests
        info = _requests.get(
            'https://oauth2.googleapis.com/tokeninfo',
            params={'id_token': id_token},
            timeout=20,
        ).json()
    except Exception:
        return jsonify({'success': False, 'message': 'Could not verify Google sign-in.'}), 503
    email = str(info.get('email') or '').strip().lower()
    aud = str(info.get('aud') or '').strip()
    expected_aud = (os.environ.get('GOOGLE_CLIENT_ID') or '').strip()
    email_verified = str(info.get('email_verified') or info.get('verified_email') or '').lower()
    if not email or email_verified in ('false', '0'):
        return jsonify({'success': False, 'message': 'Google did not return a verified email.'}), 403
    if expected_aud and aud and aud != expected_aud:
        return jsonify({'success': False, 'message': 'Google token audience was rejected.'}), 403
    session, error = _issue_staff_mobile_session(email)
    if error:
        body, status = error
        return jsonify(body), status
    return jsonify(session)


@app.route('/api/admin/me', methods=['GET'])
def admin_me():
    staff = accepted_staff()
    if not staff:
        payload = {'authenticated': False, 'google_login': staff_auth.google_configured()}
        if not payload['google_login'] and (_is_loopback() or _mobile_local_login_enabled()):
            payload['local_staff'] = sorted(staff_auth.staff_emails())
        return jsonify(payload), 401
    return jsonify({
        'authenticated': True,
        'email': staff.get('email'),
        'role': staff.get('role'),
        'can_od': staff_auth.can_od(staff),
        'google_login': staff_auth.google_configured(),
        'mode': 'supervisor',
        'success': True,
    })


@app.route('/admin/local-login', methods=['POST'])
def admin_local_login():
    if staff_auth.google_configured() or not _is_loopback():
        return render_template(
            'admin_forbidden.html',
            message='Local sign-in is only available on this computer when Google Sign-In is not configured.',
        ), 403
    email = (request.form.get('email') or '').strip().lower()
    if email not in staff_auth.staff_emails():
        return render_template('admin_forbidden.html', message='That Gmail is not on the SMT staff list.'), 403
    token = staff_auth.issue_token(email)
    if not token or _local_identity_rejected(email):
        return render_template('admin_forbidden.html', message='Could not start a local staff session.'), 403
    return _set_staff_cookie(redirect('/admin'), token)


@app.route('/admin/google/login')
def admin_google_login():
    if not staff_auth.google_configured():
        return render_template(
            'admin_forbidden.html',
            message='Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET on the host.',
        ), 503
    redirect_uri = _google_redirect_uri()
    state = staff_auth.dump_state({'next': staff_auth.safe_local_path(request.args.get('next'))})
    return redirect(staff_auth.google_authorize_url(redirect_uri, state))


@app.route('/admin/google/callback')
def admin_google_callback():
    if not staff_auth.google_configured():
        return redirect('/admin')
    error = request.args.get('error')
    if error:
        return redirect('/admin?login_error=google')
    code = request.args.get('code') or ''
    redirect_uri = _google_redirect_uri()
    email, fail = staff_auth.google_exchange(code, redirect_uri)
    if fail or not email:
        return redirect('/admin?login_error=google')
    token = staff_auth.issue_token(email)
    if not token or _local_identity_rejected(email):
        return redirect('/admin?login_error=not_allowed')
    dest = '/admin'
    try:
        payload = staff_auth.load_state(request.args.get('state') or '', max_age=600)
        dest = payload.get('next') or dest
    except (BadSignature, SignatureExpired, TypeError, ValueError):
        pass
    dest = staff_auth.safe_local_path(dest)
    resp = redirect(dest)
    return _set_staff_cookie(resp, token)


@app.route('/api/admin/logout', methods=['POST'])
def admin_logout():
    resp = make_response(jsonify({"ok": True}), 200)
    return _clear_staff_cookie(resp)


@app.route('/api/inquiries', methods=['GET'])
def get_inquiries():
    if not is_staff_request():
        return jsonify({"error": "Unauthorized Access"}), 401

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM inquiries ORDER BY created_at DESC')
    rows = cursor.fetchall()
    conn.close()

    inquiries = []
    for r in rows:
        inquiries.append({
            "id": r["id"],
            "name": r["name"],
            "email": r["email"],
            "phone": r["phone"],
            "company": r["company"],
            "service_type": r["service_type"],
            "employee_count": r["employee_count"],
            "details": r["details"],
            "status": r["status"],
            "created_at": r["created_at"]
        })

    return jsonify(inquiries)


@app.route('/api/inquiries/<int:inquiry_id>/status', methods=['POST'])
def update_inquiry_status(inquiry_id):
    if not is_staff_request():
        return jsonify({"error": "Unauthorized Access"}), 401

    data = request.get_json()
    status = data.get('status')
    if status not in ['Pending', 'In Progress', 'Completed']:
        return jsonify({"error": "Invalid status value"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE inquiries SET status = ? WHERE id = ?', (status, inquiry_id))
    conn.commit()
    conn.close()

    return jsonify({"message": f"Inquiry status updated to {status}"})


@app.route('/api/inquiries/<int:inquiry_id>/quote', methods=['POST'])
def record_outstation_quote(inquiry_id):
    """Record a staff-only manual outstation quote in the existing inquiry log."""
    import outstation_quotes

    staff = accepted_staff()
    if not staff:
        return jsonify({"error": "Unauthorized Access"}), 401
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Quote details are not valid"}), 400
    conn = get_db_connection()
    try:
        result = outstation_quotes.record_manual_quote(
            conn,
            inquiry_id,
            data.get('amount'),
            data.get('notes', ''),
            staff.get('email'),
        )
    except sqlite3.Error:
        app.logger.exception('Could not record manual outstation quote for inquiry %s', inquiry_id)
        return jsonify({"error": "Manual quote could not be saved"}), 500
    finally:
        conn.close()
    if not result.get('ok'):
        return jsonify({"error": result.get('error')}), result.get('status', 400)
    return jsonify({
        "message": "Manual quote recorded for staff. It has not been sent to the customer.",
        "quote_number": result["quote_number"],
        "amount": result["amount"],
        "recorded_at": result["recorded_at"],
    }), 201


@app.route('/api/stats', methods=['GET'])
def get_stats():
    if not is_staff_request():
        return jsonify({"error": "Unauthorized Access"}), 401

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute('SELECT COUNT(*) FROM inquiries')
    total = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM inquiries WHERE status = "Pending"')
    pending = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM inquiries WHERE status = "In Progress"')
    in_progress = cursor.fetchone()[0]

    cursor.execute('SELECT COUNT(*) FROM inquiries WHERE status = "Completed"')
    completed = cursor.fetchone()[0]

    # Service distribution
    cursor.execute('SELECT service_type, COUNT(*) FROM inquiries GROUP BY service_type')
    services = {row[0]: row[1] for row in cursor.fetchall()}

    conn.close()

    return jsonify({
        "total": total,
        "pending": pending,
        "in_progress": in_progress,
        "completed": completed,
        "services": services,
        "zoho_connected": bool(append_inquiry_to_sheet) and _zoho_ok()
    })


@app.route('/api/chat', methods=['POST'])
def helpdesk_chat():
    try:
        data = request.get_json()
        user_message = data.get('message', '').strip().lower()
        session_id = data.get('session_id', 'anonymous')

        if not user_message:
            return jsonify({"response": "I didn't receive any message. How can I assist you today?"})

        # Smart Response Engine based on SMT info
        response = ""

        if any(w in user_message for w in ["hi", "hello", "hey", "greetings"]):
            response = "Hello! Welcome to Shree Maruthi Travels (SMT) Helpdesk. How can I assist you with your transportation needs today?"
        
        elif any(w in user_message for w in ["contact", "phone", "number", "call", "proprietor", "owner"]):
            response = ("You can contact SMT at +91 9611975999. "
                        "Our proprietor, Mr. Byre Gowda, will be glad to assist you. "
                        "Alternatively, you can email us at shreemaruthitravels5999@gmail.com.")
        
        elif any(w in user_message for w in ["email", "mail"]):
            response = "You can write to us at shreemaruthitravels5999@gmail.com for any queries, bookings, or formal proposals."

        elif any(w in user_message for w in ["address", "location", "office", "where"]):
            response = ("Our head office is located at: "
                        "No. 374C, 1st Floor, 4th Cross, 9th Main, 1st Stage, Gubbalala, "
                        "Near Pride Apartment, Jayanagar Housing Society Layout, Bangalore – 560061.")

        elif any(w in user_message for w in ["services", "what do you do", "type of"]):
            response = ("We specialize in Employee Transportation Services (ETS) since 2017. "
                        "Additionally, we offer:\n"
                        "1. Corporate ETS (tailored route schedules)\n"
                        "2. Rental Services (well-maintained cars/buses for short/long term)\n"
                        "3. Airport Pick-up & Drop (punctual transfers)\n"
                        "4. Outstation Travels (comfort travel with professional drivers)")

        elif any(w in user_message for w in ["fleet", "vehicle", "car", "bus", "sedan", "tempo", "urbania", "crysta", "dzire", "tigor"]):
            response = ("Our premium corporate fleet includes:\n"
                        "• Maruti Suzuki Dzire (Reliable Premium Sedan - 4 Pax)\n"
                        "• Tata Tigor EV (Sustainable Electric Sedan - 4 Pax)\n"
                        "• Toyota Innova Crysta (Spacious Executive MPV - 6-7 Pax)\n"
                        "• Force Urbania TT (Next-Gen Premium Mini-Bus - 12-17 Pax)\n"
                        "• Premium Commuter Bus (Normal Commuter Bus Facility - 30-50 Pax)\n\n"
                        "All SMT vehicles are equipped with GPS tracking, First-Aid kits, stereos, and are operated by professional, verified drivers.")

        elif any(w in user_message for w in ["accessory", "accessories", "gps", "safety", "stereo"]):
            response = ("To ensure optimal safety and passenger comfort, all our vehicles are equipped with: "
                        "GPS tracking, First-Aid kits, stereos, and our drivers are equipped with mobile phones for seamless communication.")

        elif any(w in user_message for w in ["mission", "vision", "goal", "why choose"]):
            response = ("Our Mission is to emerge as a leading corporate transportation service provider in Bangalore. "
                        "Our Vision focuses on 'Proactive Operations' (anticipating challenges before they occur), "
                        "'Prevention over Cure' (strict safety/reliability priorities), and 'Continuous Improvement'.")

        elif any(w in user_message for w in ["partner", "client", "customer", "amazon", "tcs", "ola", "uber"]):
            response = ("We have partnered with leading organizations including Amazon, TCS (Tata Consultancy Services), "
                        "Optum, Fidelity, Ola, Uber, Nutanix, Golden Ikon, and Srinivasa Rent-A-Cab.")

        elif any(w in user_message for w in ["book", "price", "rate", "cost", "quote", "hire"]):
            response = ("For custom quotes and bookings, please complete the multi-step Quote form available in the "
                        "'Book Now' section of our website. SMT offers highly competitive and cost-optimized rates tailored "
                        "specifically to your requirements!")

        elif any(w in user_message for w in ["helpdesk", "support", "time", "hours", "operation"]):
            response = "Our operations and helpdesk support are available 24/7. We provide continuous support to ensure smooth transportation operations at all hours!"

        else:
            response = ("I'm sorry, I didn't quite catch that. Here is what I can help you with:\n"
                        "- Details on SMT Services & Fleet Accessories\n"
                        "- Office Address and Mr. Byre Gowda's contact details\n"
                        "- Our Corporate Partners & Values\n"
                        "- Booking inquiry procedures. Feel free to ask!")

        # Log chat to SQLite DB
        conn = get_db_connection()
        cursor = conn.cursor()
        created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        cursor.execute('''
            INSERT INTO chat_logs (session_id, user_message, bot_response, created_at)
            VALUES (?, ?, ?, ?)
        ''', (session_id, user_message, response, created_at))
        conn.commit()
        conn.close()

        return jsonify({"response": response})
    except Exception as e:
        return jsonify({"response": f"Error handling request: {str(e)}"}), 500


def check_admin_auth():
    return is_staff_request()


@app.route('/api/admin/cabs', methods=['GET', 'POST'])
def handle_cabs():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'GET':
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM cabs ORDER BY is_ev DESC, reg_number ASC')
        rows = cursor.fetchall()
        conn.close()
        
        cabs = []
        for r in rows:
            cabs.append({
                "id": r["id"],
                "reg_number": r["reg_number"],
                "model": r["model"],
                "capacity": r["capacity"],
                "fuel_type": r["fuel_type"],
                "status": r["status"],
                "is_ev": r["is_ev"],
                "battery_capacity": r["battery_capacity"],
                "charge_status": r["charge_status"],
                "range_km": r["range_km"]
            })
        return jsonify(cabs)
        
    elif request.method == 'POST':
        data = request.get_json()
        reg_number = data.get('reg_number')
        model = data.get('model')
        capacity = data.get('capacity')
        fuel_type = data.get('fuel_type')
        status = data.get('status', 'Active')
        is_ev = int(data.get('is_ev', 0))
        battery_capacity = data.get('battery_capacity')
        charge_status = data.get('charge_status')
        range_km = data.get('range_km')
        
        # Parse numeric values safely
        try:
            capacity = int(capacity)
        except:
            capacity = 4
            
        if charge_status is not None and charge_status != "":
            try: charge_status = int(charge_status)
            except: charge_status = None
        else:
            charge_status = None
            
        if range_km is not None and range_km != "":
            try: range_km = int(range_km)
            except: range_km = None
        else:
            range_km = None
        
        if not reg_number or not model or not capacity or not fuel_type:
            return jsonify({"error": "Missing required cab fields"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO cabs (reg_number, model, capacity, fuel_type, status, is_ev, battery_capacity, charge_status, range_km)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (reg_number, model, capacity, fuel_type, status, is_ev, battery_capacity, charge_status, range_km))
            conn.commit()
            conn.close()
            return jsonify({"message": "Cab added successfully"}), 201
        except sqlite3.IntegrityError:
            return jsonify({"error": "Cab with this registration number already exists"}), 400
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/cabs/<int:cab_id>', methods=['PUT', 'DELETE'])
def handle_cab_detail(cab_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'PUT':
        data = request.get_json()
        reg_number = data.get('reg_number')
        model = data.get('model')
        capacity = data.get('capacity')
        fuel_type = data.get('fuel_type')
        status = data.get('status')
        is_ev = int(data.get('is_ev', 0))
        battery_capacity = data.get('battery_capacity')
        charge_status = data.get('charge_status')
        range_km = data.get('range_km')
        
        # Parse numeric values safely
        try:
            capacity = int(capacity)
        except:
            capacity = 4
            
        if charge_status is not None and charge_status != "":
            try: charge_status = int(charge_status)
            except: charge_status = None
        else:
            charge_status = None
            
        if range_km is not None and range_km != "":
            try: range_km = int(range_km)
            except: range_km = None
        else:
            range_km = None
        
        if not reg_number or not model or not capacity or not fuel_type:
            return jsonify({"error": "Missing required fields"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE cabs 
                SET reg_number=?, model=?, capacity=?, fuel_type=?, status=?, is_ev=?, battery_capacity=?, charge_status=?, range_km=?
                WHERE id=?
            ''', (reg_number, model, capacity, fuel_type, status, is_ev, battery_capacity, charge_status, range_km, cab_id))
            conn.commit()
            conn.close()
            return jsonify({"message": "Cab updated successfully"})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
            
    elif request.method == 'DELETE':
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('UPDATE drivers SET assigned_cab_id = NULL WHERE assigned_cab_id = ?', (cab_id,))
            cursor.execute('DELETE FROM company_cabs WHERE cab_id = ?', (cab_id,))
            cursor.execute('DELETE FROM cab_documents WHERE cab_id = ?', (cab_id,))
            cursor.execute('DELETE FROM cabs WHERE id = ?', (cab_id,))
            conn.commit()
            conn.close()
            return jsonify({"message": "Cab deleted successfully"})
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/cabs/<int:cab_id>/documents', methods=['GET', 'POST'])
def handle_cab_documents(cab_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'GET':
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM cab_documents WHERE cab_id = ? ORDER BY expiry_date ASC', (cab_id,))
        rows = cursor.fetchall()
        conn.close()
        
        docs = []
        for r in rows:
            docs.append({
                "id": r["id"],
                "cab_id": r["cab_id"],
                "doc_type": r["doc_type"],
                "doc_number": r["doc_number"],
                "expiry_date": r["expiry_date"]
            })
        return jsonify(docs)
        
    elif request.method == 'POST':
        data = request.get_json()
        doc_type = data.get('doc_type')
        doc_number = data.get('doc_number')
        expiry_date = data.get('expiry_date')
        
        if not doc_type or not doc_number or not expiry_date:
            return jsonify({"error": "Missing required document fields"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO cab_documents (cab_id, doc_type, doc_number, expiry_date)
                VALUES (?, ?, ?, ?)
            ''', (cab_id, doc_type, doc_number, expiry_date))
            conn.commit()
            conn.close()
            return jsonify({"message": "Document added successfully"}), 201
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/documents/<int:doc_id>', methods=['DELETE'])
def delete_document(doc_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM cab_documents WHERE id = ?', (doc_id,))
        conn.commit()
        conn.close()
        return jsonify({"message": "Document deleted successfully"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/admin/drivers', methods=['GET', 'POST'])
def handle_drivers():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'GET':
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT drivers.*, cabs.reg_number as cab_reg, cabs.model as cab_model 
            FROM drivers 
            LEFT JOIN cabs ON drivers.assigned_cab_id = cabs.id 
            ORDER BY drivers.name ASC
        ''')
        rows = cursor.fetchall()
        conn.close()
        
        drivers = []
        for r in rows:
            drivers.append({
                "id": r["id"],
                "name": r["name"],
                "phone": r["phone"],
                "license_number": r["license_number"],
                "license_expiry": r["license_expiry"],
                "status": r["status"],
                "assigned_cab_id": r["assigned_cab_id"],
                "cab_reg": r["cab_reg"] if r["cab_reg"] else "Unassigned",
                "cab_model": r["cab_model"] if r["cab_model"] else ""
            })
        return jsonify(drivers)
        
    elif request.method == 'POST':
        data = request.get_json()
        name = data.get('name')
        phone = data.get('phone')
        license_number = data.get('license_number')
        license_expiry = data.get('license_expiry')
        status = data.get('status', 'Active')
        assigned_cab_id = data.get('assigned_cab_id')
        
        if assigned_cab_id == "" or assigned_cab_id == "None" or assigned_cab_id == "null" or assigned_cab_id is None:
            assigned_cab_id = None
        else:
            try: assigned_cab_id = int(assigned_cab_id)
            except: assigned_cab_id = None
            
        if not name or not phone or not license_number or not license_expiry:
            return jsonify({"error": "Missing required driver fields"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO drivers (name, phone, license_number, license_expiry, status, assigned_cab_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (name, phone, license_number, license_expiry, status, assigned_cab_id))
            conn.commit()
            conn.close()
            return jsonify({"message": "Driver added successfully"}), 201
        except sqlite3.IntegrityError:
            return jsonify({"error": "License number already registered"}), 400
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/drivers/<int:driver_id>', methods=['PUT', 'DELETE'])
def handle_driver_detail(driver_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'PUT':
        data = request.get_json()
        name = data.get('name')
        phone = data.get('phone')
        license_number = data.get('license_number')
        license_expiry = data.get('license_expiry')
        status = data.get('status')
        assigned_cab_id = data.get('assigned_cab_id')
        
        if assigned_cab_id == "" or assigned_cab_id == "None" or assigned_cab_id == "null" or assigned_cab_id is None:
            assigned_cab_id = None
        else:
            try: assigned_cab_id = int(assigned_cab_id)
            except: assigned_cab_id = None
            
        if not name or not phone or not license_number or not license_expiry:
            return jsonify({"error": "Missing required fields"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE drivers 
                SET name=?, phone=?, license_number=?, license_expiry=?, status=?, assigned_cab_id=?
                WHERE id=?
            ''', (name, phone, license_number, license_expiry, status, assigned_cab_id, driver_id))
            conn.commit()
            conn.close()
            return jsonify({"message": "Driver updated successfully"})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
            
    elif request.method == 'DELETE':
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('DELETE FROM company_cabs WHERE driver_id = ?', (driver_id,))
            cursor.execute('DELETE FROM drivers WHERE id = ?', (driver_id,))
            conn.commit()
            conn.close()
            return jsonify({"message": "Driver deleted successfully"})
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/companies', methods=['GET', 'POST'])
def handle_companies():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'GET':
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM companies ORDER BY name ASC')
        rows = cursor.fetchall()
        conn.close()
        
        companies = []
        for r in rows:
            companies.append({
                "id": r["id"],
                "name": r["name"],
                "contact_person": r["contact_person"],
                "contact_email": r["contact_email"],
                "contact_phone": r["contact_phone"],
                "address": r["address"]
            })
        return jsonify(companies)
        
    elif request.method == 'POST':
        data = request.get_json()
        name = data.get('name')
        contact_person = data.get('contact_person')
        contact_email = data.get('contact_email')
        contact_phone = data.get('contact_phone')
        address = data.get('address')
        
        if not name:
            return jsonify({"error": "Company name is required"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO companies (name, contact_person, contact_email, contact_phone, address)
                VALUES (?, ?, ?, ?, ?)
            ''', (name, contact_person, contact_email, contact_phone, address))
            conn.commit()
            conn.close()
            return jsonify({"message": "Company added successfully"}), 201
        except sqlite3.IntegrityError:
            return jsonify({"error": "Company with this name already exists"}), 400
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/companies/<int:company_id>', methods=['PUT', 'DELETE'])
def handle_company_detail(company_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'PUT':
        data = request.get_json()
        name = data.get('name')
        contact_person = data.get('contact_person')
        contact_email = data.get('contact_email')
        contact_phone = data.get('contact_phone')
        address = data.get('address')
        
        if not name:
            return jsonify({"error": "Company name is required"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE companies 
                SET name=?, contact_person=?, contact_email=?, contact_phone=?, address=?
                WHERE id=?
            ''', (name, contact_person, contact_email, contact_phone, address, company_id))
            conn.commit()
            conn.close()
            return jsonify({"message": "Company updated successfully"})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
            
    elif request.method == 'DELETE':
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('DELETE FROM company_cabs WHERE company_id = ?', (company_id,))
            cursor.execute('DELETE FROM companies WHERE id = ?', (company_id,))
            conn.commit()
            conn.close()
            return jsonify({"message": "Company deleted successfully"})
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/companies/<int:company_id>/assignments', methods=['GET', 'POST'])
def handle_company_assignments(company_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    if request.method == 'GET':
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT company_cabs.id as assignment_id, cabs.id as cab_id, cabs.reg_number as cab_reg, cabs.model as cab_model,
                   drivers.id as driver_id, drivers.name as driver_name, drivers.phone as driver_phone
            FROM company_cabs
            JOIN cabs ON company_cabs.cab_id = cabs.id
            JOIN drivers ON company_cabs.driver_id = drivers.id
            WHERE company_cabs.company_id = ?
        ''', (company_id,))
        rows = cursor.fetchall()
        conn.close()
        
        assignments = []
        for r in rows:
            assignments.append({
                "assignment_id": r["assignment_id"],
                "cab_id": r["cab_id"],
                "cab_reg": r["cab_reg"],
                "cab_model": r["cab_model"],
                "driver_id": r["driver_id"],
                "driver_name": r["driver_name"],
                "driver_phone": r["driver_phone"]
            })
        return jsonify(assignments)
        
    elif request.method == 'POST':
        data = request.get_json()
        cab_id = data.get('cab_id')
        driver_id = data.get('driver_id')
        
        if not cab_id or not driver_id:
            return jsonify({"error": "Cab and Driver must be selected"}), 400
            
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO company_cabs (company_id, cab_id, driver_id)
                VALUES (?, ?, ?)
            ''', (company_id, cab_id, driver_id))
            conn.commit()
            conn.close()
            return jsonify({"message": "Cab and Driver assigned successfully"}), 201
        except Exception as e:
            return jsonify({"error": str(e)}), 500


@app.route('/api/admin/assignments/<int:assignment_id>', methods=['DELETE'])
def delete_assignment(assignment_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM company_cabs WHERE id = ?', (assignment_id,))
        conn.commit()
        conn.close()
        return jsonify({"message": "Assignment removed successfully"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# --- LIVE TRACKING & SIMULATION ENDPOINTS ---

@app.route('/api/admin/trips', methods=['GET'])
def get_trips():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Fetch active trips
    cursor.execute('''
        SELECT t.*, c.reg_number as cab_reg, c.model as cab_model, c.fuel_type as cab_fuel, c.is_ev as cab_is_ev,
               d.name as driver_name, d.phone as driver_phone,
               co.name as company_name
        FROM trips t
        JOIN cabs c ON t.cab_id = c.id
        JOIN drivers d ON t.driver_id = d.id
        JOIN companies co ON t.company_id = co.id
        ORDER BY t.created_at DESC
    ''')
    rows = cursor.fetchall()
    
    trips = []
    for r in rows:
        trip_id = r["id"]
        # Fetch passengers
        cursor.execute('SELECT * FROM trip_passengers WHERE trip_id = ?', (trip_id,))
        pass_rows = cursor.fetchall()
        passengers = []
        for pr in pass_rows:
            passengers.append({
                "id": pr["id"],
                "name": pr["name"],
                "stop_name": pr["stop_name"],
                "status": pr["status"]
            })
        
        trips.append({
            "id": trip_id,
            "cab_id": r["cab_id"],
            "cab_reg": r["cab_reg"],
            "cab_model": r["cab_model"],
            "cab_fuel": r["cab_fuel"],
            "cab_is_ev": r["cab_is_ev"],
            "driver_id": r["driver_id"],
            "driver_name": r["driver_name"],
            "driver_phone": r["driver_phone"],
            "company_id": r["company_id"],
            "company_name": r["company_name"],
            "route_name": r["route_name"],
            "status": r["status"],
            "progress": r["progress"],
            "speed": r["speed"],
            "eta": r["eta"],
            "passengers": passengers,
            "created_at": r["created_at"]
        })
        
    conn.close()
    return jsonify(trips)


@app.route('/api/admin/safety-alerts', methods=['GET'])
def get_safety_alerts():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('''
        SELECT s.*, t.route_name
        FROM safety_alerts s
        JOIN trips t ON s.trip_id = t.id
        ORDER BY s.created_at DESC
    ''')
    rows = cursor.fetchall()
    conn.close()
    
    alerts = []
    for r in rows:
        alerts.append({
            "id": r["id"],
            "trip_id": r["trip_id"],
            "route_name": r["route_name"],
            "alert_type": r["alert_type"],
            "details": r["details"],
            "status": r["status"],
            "created_at": r["created_at"]
        })
    return jsonify(alerts)


@app.route('/api/admin/trips/optimize', methods=['POST'])
def optimize_trips():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Fetch all Pending inquiries
    cursor.execute('SELECT * FROM inquiries WHERE status = "Pending"')
    inquiries = cursor.fetchall()
    
    if not inquiries:
        conn.close()
        return jsonify({"message": "No pending inquiries to optimize. Submit a booking quote from client homepage first."}), 200
        
    # Fetch available Active cabs
    cursor.execute('SELECT * FROM cabs WHERE status = "Active"')
    cabs = cursor.fetchall()
    
    # Fetch active drivers
    cursor.execute('SELECT * FROM drivers WHERE status = "Active"')
    drivers = cursor.fetchall()
    
    if not cabs or not drivers:
        conn.close()
        return jsonify({"error": "Active cabs and drivers are required for routing. Please ensure cabs and drivers are registered and set to Active."}), 400
        
    # Fetch companies
    cursor.execute('SELECT * FROM companies')
    companies = cursor.fetchall()
    company_map = {c["name"].lower(): c["id"] for c in companies}
    default_company_id = companies[0]["id"] if companies else 1
    
    # Simple clustering: group inquiries by service type & company
    clusters = {}
    for inq in inquiries:
        comp_name = inq["company"] or ""
        key = (inq["service_type"], comp_name)
        if key not in clusters:
            clusters[key] = []
        clusters[key].append(inq)
        
    created_count = 0
    import random
    
    cab_idx = 0
    drv_idx = 0
    
    for key, cluster_inqs in clusters.items():
        if cab_idx >= len(cabs) or drv_idx >= len(drivers):
            cab_idx = cab_idx % len(cabs)
            drv_idx = drv_idx % len(drivers)
            
        cab = cabs[cab_idx]
        driver = drivers[drv_idx]
        cab_idx += 1
        drv_idx += 1
        
        service_type, company_name = key
        
        company_id = default_company_id
        if company_name:
            for cname, cid in company_map.items():
                if company_name.lower() in cname or cname in company_name.lower():
                    company_id = cid
                    break
                    
        route_name = f"SMT HQ ➡️ {company_name or service_type}"
        created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        # Simple ETA in future (e.g. +45 mins)
        eta = "18:45"
        
        cursor.execute('''
            INSERT INTO trips (cab_id, driver_id, company_id, route_name, status, progress, speed, eta, created_at)
            VALUES (?, ?, ?, ?, 'Scheduled', 0.0, 0, ?, ?)
        ''', (cab["id"], driver["id"], company_id, route_name, eta, created_at))
        trip_id = cursor.lastrowid
        
        # Insert passengers
        for inq in cluster_inqs:
            cursor.execute('UPDATE inquiries SET status = "In Progress" WHERE id = ?', (inq["id"],))
            cursor.execute('''
                INSERT INTO trip_passengers (trip_id, name, stop_name, status)
                VALUES (?, ?, ?, 'Pending')
            ''', (trip_id, inq["name"], inq["details"] or "Tech Park Gate"))
            
        created_count += 1
        
    conn.commit()
    conn.close()
    return jsonify({"message": f"Optimization complete. Created {created_count} active trips routes.", "trips_created": created_count})


@app.route('/api/admin/trips/simulate-tick', methods=['POST'])
def simulate_tick():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Fetch all active trips
    cursor.execute('SELECT * FROM trips WHERE status IN ("Scheduled", "En Route", "SOS Alert")')
    trips = cursor.fetchall()
    
    import random
    tick_time = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    alerts_added = 0
    
    for trip in trips:
        curr_progress = trip["progress"]
        curr_status = trip["status"]
        
        if curr_progress >= 100.0:
            cursor.execute('UPDATE trips SET status = "Completed", speed = 0, progress = 100.0 WHERE id = ?', (trip["id"],))
            cursor.execute('UPDATE trip_passengers SET status = "Dropped" WHERE trip_id = ?', (trip["id"],))
            continue
            
        new_progress = curr_progress + random.uniform(8.0, 18.0)
        if new_progress >= 100.0:
            new_progress = 100.0
            new_status = 'Completed'
            new_speed = 0
        else:
            new_status = 'En Route' if curr_status == 'Scheduled' else curr_status
            new_speed = random.randint(35, 75)
            
        cursor.execute('UPDATE trips SET progress = ?, status = ?, speed = ? WHERE id = ?', 
                       (new_progress, new_status, new_speed, trip["id"]))
        
        # EV Cab depletion logic
        cursor.execute('SELECT is_ev, charge_status, range_km FROM cabs WHERE id = ?', (trip["cab_id"],))
        cab = cursor.fetchone()
        if cab and cab["is_ev"] == 1:
            curr_soc = cab["charge_status"] if cab["charge_status"] is not None else 80
            curr_range = cab["range_km"] if cab["range_km"] is not None else 180
            new_soc = max(0, curr_soc - random.randint(2, 6))
            new_range = max(0, curr_range - random.randint(5, 15))
            cursor.execute('UPDATE cabs SET charge_status = ?, range_km = ? WHERE id = ?', (new_soc, new_range, trip["cab_id"]))
            
        # Passenger checks
        if new_progress >= 90.0:
            cursor.execute('UPDATE trip_passengers SET status = "Dropped" WHERE trip_id = ?', (trip["id"],))
        elif new_progress >= 30.0:
            cursor.execute('UPDATE trip_passengers SET status = "Onboard" WHERE trip_id = ? AND status = "Pending"', (trip["id"],))
            
        # Telemetry speeding/geofence alerts (8% chance)
        if new_status != 'Completed' and random.random() < 0.08:
            alert_type = random.choice(['Over Speeding', 'Geofence Breach'])
            details = ""
            if alert_type == 'Over Speeding':
                details = f"Vehicle speed flagged at {new_speed} km/h (Limit: 60 km/h) on Outer Ring Road corridor."
            else:
                details = "Vehicle drifted off route corridor. Automated geo-fence alert generated."
                
            cursor.execute('''
                INSERT INTO safety_alerts (trip_id, alert_type, details, status, created_at)
                VALUES (?, ?, ?, 'Active', ?)
            ''', (trip["id"], alert_type, details, tick_time))
            alerts_added += 1
            
        # SOS trigger chance (5% chance)
        if new_status not in ['Completed', 'SOS Alert'] and random.random() < 0.05:
            cursor.execute('UPDATE trips SET status = "SOS Alert", speed = 0 WHERE id = ?', (trip["id"],))
            cursor.execute('''
                INSERT INTO safety_alerts (trip_id, alert_type, details, status, created_at)
                VALUES (?, 'SOS Panic', 'Passenger SOS Panic Button Triggered. Cabin audio link initiated.', 'Active', ?)
            ''', (trip["id"], tick_time))
            alerts_added += 1
            
    conn.commit()
    conn.close()
    return jsonify({"message": "Simulation tick complete.", "alerts_generated": alerts_added})


@app.route('/api/admin/trips/<int:trip_id>/sos', methods=['POST'])
def trigger_sos(trip_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE trips SET status = "SOS Alert", speed = 0 WHERE id = ?', (trip_id,))
    created_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    cursor.execute('''
        INSERT INTO safety_alerts (trip_id, alert_type, details, status, created_at)
        VALUES (?, 'SOS Panic', 'Manual Dispatch SOS Panic Triggered by Operator.', 'Active', ?)
    ''', (trip_id, created_at))
    conn.commit()
    conn.close()
    return jsonify({"message": "SOS Panic Alarm broadcasted to vehicle."})


@app.route('/api/admin/trips/<int:trip_id>/resolve-sos', methods=['POST'])
def resolve_sos(trip_id):
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE trips SET status = "En Route" WHERE id = ?', (trip_id,))
    cursor.execute('UPDATE safety_alerts SET status = "Resolved" WHERE trip_id = ?', (trip_id,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Safety Alarm resolved. Vehicle returned to route grid."})


@app.route('/api/admin/trips/clear', methods=['DELETE'])
def clear_trips():
    if not check_admin_auth():
        return jsonify({"error": "Unauthorized Access"}), 401
        
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM trip_passengers')
    cursor.execute('DELETE FROM safety_alerts')
    cursor.execute('DELETE FROM trips')
    cursor.execute('UPDATE inquiries SET status = "Pending" WHERE status = "In Progress"')
    conn.commit()
    conn.close()
    return jsonify({"message": "Simulation cleared and database tables reset."})


def _proxy_to(target_base, subpath=''):
    url = target_base.rstrip('/') + '/' + subpath.lstrip('/')
    if request.query_string:
        url += '?' + request.query_string.decode('utf-8', 'ignore')
    hop = {'host', 'cookie', 'content-length', 'origin'}
    headers = {k: v for k, v in request.headers if k.lower() not in hop}
    try:
        import requests as http
        upstream = http.request(
            method=request.method,
            url=url,
            headers=headers,
            data=request.get_data(),
            allow_redirects=False,
            timeout=(5, 90),
        )
    except Exception:
        return None
    skip = {'content-encoding', 'content-length', 'transfer-encoding', 'connection'}
    out_headers = [(k, v) for k, v in upstream.headers.items() if k.lower() not in skip]
    return Response(upstream.content, upstream.status_code, out_headers)


@app.route('/admin/invoices')
def admin_invoices_root():
    denied = require_staff_page()
    if denied:
        return denied
    return redirect('/admin/invoices/')


@app.route('/admin/invoices/')
@app.route('/admin/invoices/<path:filename>')
def admin_invoices(filename='index.html'):
    denied = require_staff_page()
    if denied:
        return denied
    return send_from_directory(invoices_dir, filename)


@app.route('/admin/zoho', methods=['GET'])
def admin_zoho():
    denied = require_staff_page()
    if denied:
        return denied
    from zoho_sheet import connection_status
    return render_template('admin_zoho.html', status=connection_status())


@app.route('/admin/zoho/connect', methods=['POST'])
def admin_zoho_connect():
    if not is_staff_request():
        return jsonify({'success': False, 'message': 'Login required'}), 401
    from zoho_sheet import connection_status, ensure_app_worksheets, exchange_grant_code
    payload = request.get_json(silent=True) or request.form
    result = exchange_grant_code((payload.get('code') or '').strip())
    if result.get('success'):
        ensure_app_worksheets()
        import rac_store
        rac_store.reset()
    result['status'] = connection_status()
    return jsonify(result)


@app.route('/admin/files', methods=['GET'])
def admin_files():
    denied = require_staff_page()
    if denied:
        return denied
    import zoho_workdrive
    files = []
    error = ''
    try:
        files = zoho_workdrive.list_files()
    except Exception as exc:
        error = str(exc)
    return render_template('admin_files.html', status=zoho_workdrive.connection_status(), files=files, error=error)


@app.route('/admin/files/connect', methods=['POST'])
def admin_files_connect():
    if not is_staff_request():
        return jsonify({'success': False, 'message': 'Login required'}), 401
    import zoho_workdrive
    payload = request.get_json(silent=True) or request.form
    result = zoho_workdrive.exchange_grant_code((payload.get('code') or '').strip())
    result['status'] = zoho_workdrive.connection_status()
    return jsonify(result)


@app.route('/api/admin/files', methods=['POST'])
def admin_files_upload():
    if not is_staff_request():
        return jsonify({'error': 'Unauthorized Access'}), 401
    upload = request.files.get('file')
    if not upload or not upload.filename:
        return jsonify({'error': 'Choose a file'}), 400
    kind = (request.form.get('kind') or 'upload').strip() or 'upload'
    import file_archive
    result = file_archive.archive_bytes(kind, upload.filename, upload.read())
    status = 201 if result.get('ok') else 400
    return jsonify(result), status


@app.route('/admin/trips', methods=['GET'])
def admin_trips():
    denied = require_staff_page()
    if denied:
        return denied
    return render_template('admin_trips.html')


@app.route('/admin/trips/generate', methods=['POST'])
def admin_trips_generate():
    denied = require_staff_page()
    if denied:
        return denied
    upload = request.files.get('excel_file')
    if not upload or not upload.filename:
        return render_template('admin_trips.html', error='Please choose an Excel (.xlsx) file.'), 400

    import importlib.util
    import tempfile

    spec = importlib.util.spec_from_file_location(
        'trip_sheet_generator',
        os.path.join(trips_dir, 'trip_sheet_generator.py')
    )
    trip_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(trip_mod)

    with tempfile.TemporaryDirectory() as tmp:
        excel_path = os.path.join(tmp, 'input.xlsx')
        pdf_path = os.path.join(tmp, 'Trip_Sheets.pdf')
        upload.save(excel_path)
        try:
            trip_mod.generate_trip_sheets(excel_path, pdf_path)
        except Exception as err:
            return render_template(
                'admin_trips.html',
                error=f'Could not build the PDF: {err}',
            ), 400
        with open(excel_path, 'rb') as excel_handle:
            excel_bytes = excel_handle.read()
        with open(pdf_path, 'rb') as pdf:
            data = pdf.read()
    try:
        import file_archive
        file_archive.archive_bytes('trip-excel', upload.filename, excel_bytes)
        file_archive.archive_bytes('trip-pdf', 'Trip_Sheets.pdf', data)
    except Exception as exc:
        print(f'[TRIPS] WorkDrive archive skipped: {exc}')
    resp = make_response(data)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = 'attachment; filename=Trip_Sheets.pdf'
    return resp


@app.route('/admin/dispatch/', defaults={'path': ''})
@app.route('/admin/dispatch/<path:path>', methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'])
def admin_dispatch(path):
    denied = require_staff_page()
    if denied:
        return denied
    index = os.path.join(rac_dist_dir, 'index.html')
    if os.path.isfile(index):
        if path:
            wanted = os.path.normpath(os.path.join(rac_dist_dir, path))
            root = os.path.normpath(rac_dist_dir)
            if wanted.startswith(root + os.sep) and os.path.isfile(wanted):
                return send_from_directory(rac_dist_dir, path)
        return send_from_directory(rac_dist_dir, 'index.html')
    proxied = _proxy_to(RAC_FRONTEND_URL, ('admin/dispatch/' + path).strip('/'))
    if proxied is not None:
        return proxied
    proxied = _proxy_to(RAC_FRONTEND_URL, path)
    if proxied is not None:
        return proxied
    return render_template('dispatch_offline.html', configured=True), 503


def _mount_od_workspace():
    od_root = os.path.join(site_root, 'od_workspace')
    if not os.path.isdir(os.path.join(od_root, 'server')):
        print('[WARN] OD workspace folder is missing')
        return
    if od_root not in sys.path:
        sys.path.insert(0, od_root)
    try:
        from a2wsgi import ASGIMiddleware
        from werkzeug.middleware.dispatcher import DispatcherMiddleware
        from server.main import app as od_app
    except Exception as exc:
        print(f'[WARN] OD workspace not mounted: {exc}')
        return
    app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {
        '/admin/workspace': ASGIMiddleware(od_app),
    })


_mount_od_workspace()


if __name__ == '__main__':
    # Running locally
    app.run(host='0.0.0.0', port=5000, debug=True)
