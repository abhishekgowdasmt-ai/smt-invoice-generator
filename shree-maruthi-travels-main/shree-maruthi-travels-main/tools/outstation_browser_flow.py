"""Child of check_isolated_legacy.py. Uses only its temporary application copy."""
import logging
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import threading

from werkzeug.serving import make_server


def run(browser):
    root = Path(__file__).resolve().parents[1]
    if (root.parent != Path(tempfile.gettempdir()).resolve() or not root.name.startswith("smt-flask-tests-")
            or (root / ".env").exists() or (root / "backend/.env").exists()):
        raise RuntimeError("Run via check_isolated_legacy.py --browser")
    sys.path[:0] = [str(root), str(root / "backend")]
    from backend import app as module

    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    notices = []
    module.send_inquiry_email = lambda data: notices.append(data["service_type"])
    module.append_inquiry_to_sheet = None
    nonce = secrets.token_urlsafe(24)

    @module.app.after_request
    def local_assets_only(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'")
        return response

    @module.app.get("/" + nonce)
    def acceptance_page():
        from flask import make_response
        response = make_response(HARNESS)
        response.set_cookie(module.STAFF_COOKIE, module.staff_auth.issue_token("supervisor@example.invalid"),
                            httponly=True, samesite="Strict", path="/")
        return response

    server = make_server("127.0.0.1", 0, module.app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([browser, "--headless", "--disable-gpu", "--no-first-run",
                                 "--disable-background-networking", "--no-proxy-server", "--disable-sync",
                                 "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1", "--user-data-dir=" + str(root / "chrome"),
                                 "--virtual-time-budget=30000", "--dump-dom",
                                 f"http://127.0.0.1:{server.server_port}/{nonce}"],
                                capture_output=True, timeout=60, check=False)
        if b'data-result="passed"' not in result.stdout or notices != ["Outstation"]:
            phase = re.search(rb'<body[^>]*data-stage="([a-z -]+)"', result.stdout)
            title = re.search(rb"<title>([^<]{0,120})</title>", result.stdout)
            raise RuntimeError(f"Chrome exit {result.returncode}, DOM bytes {len(result.stdout)}, "
                               f"title {title[1].decode(errors='replace') if title else '(none)'}, "
                               f"stage {phase[1].decode() if phase else 'startup'}")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
    print("Outstation browser acceptance passed: form, staff quote, persisted history and mocked notification.")
    print("Round-trip payout forms passed with synthetic API responses for GPS review, creation and legacy adjustment.")


HARNESS = """<!doctype html><body data-stage="startup"><iframe id="view"></iframe><script>
(async () => {
    const view = document.querySelector('#view');
    const stage = s => { document.body.dataset.stage = s; };
    const open = path => new Promise(resolve => { view.onload = resolve; view.src = path; });
    const wait = async fn => {
        for (let i = 0; i < 200; i++) {
            const v = await fn();
            if (v) return v;
            await new Promise(r => setTimeout(r, 30));
        }
        throw new Error('timed out');
    };
    stage('public form'); await open('/');
    const d = view.contentDocument, form = d.querySelector('#outstation-form');
    view.contentWindow.alert = () => {};
    const values = {pickup:'Test origin',drop:'Test destination',date:'2031-03-08',
        'return-date':'2031-03-09',time:'09:00',phone:'0000000000',name:'Test rider',
        email:'rider@example.invalid',passengers:'3',notes:'Browser request'};
    for (const [key, value] of Object.entries(values)) d.getElementById('out-' + key).value = value;
    const vehicle = d.getElementById('out-vehicle'); vehicle.selectedIndex = 1;
    form.requestSubmit(); stage('request persistence');
    await wait(() => d.getElementById('out-pickup').value === '');
    await open('/admin#inquiries'); stage('staff inquiry list');
    const admin = view.contentDocument;
    const quote = await wait(() => admin.querySelector('button[onclick^="openManualOutstationQuote"]'));
    quote.click(); stage('staff quote');
    admin.getElementById('outstation-quote-amount').value = '7350';
    admin.getElementById('outstation-quote-notes').value = 'Includes tolls';
    admin.querySelector('button[onclick^="submitManualOutstationQuote"]').click();
    await wait(() => admin.body.textContent.includes('7,350.00'));
    stage('verify after reload'); await open('/admin?refresh=1#inquiries');
    await wait(() => view.contentDocument.body.textContent.includes('7,350.00'));
    const text = view.contentDocument.body.textContent;
    for (const value of ['Browser request','Test destination','Includes tolls','Recorded by: supervisor@example.invalid']) {
        if (!text.includes(value)) throw Error('missing saved detail');
    }
    stage('round trip payout');
    const w = view.contentWindow, doc = view.contentDocument;
    const field = name => doc.getElementById('pg-fin-pay-' + name);
    const booking = {id:'review-booking',round_trip:true,trip_date:'2031-03-08'};
    const writes = [];
    w.fetchPgFinance = () => {};
    w.fetch = async (path, options = {}) => {
        let data;
        if (path.startsWith('/api/drivers?')) data = [];
        else if (path.startsWith('/api/operations/bookings?')) data = [booking];
        else if (path.endsWith('/assignments')) data = {booking,assignments:[{id:'completed-duty',status:'completed'}]};
        else if (path.endsWith('/gps')) data = {booking_reference:'review-booking',planned_start:'Test origin',
            points:[{recorded_at:'2031-03-08T06:00:00Z',latitude:12.9716,longitude:77.5946}],point_count:1};
        else if (path.startsWith('/api/finance/payouts')) writes.push([path, options.method, JSON.parse(options.body)]);
        else throw Error('unexpected finance request');
        return {ok:true,json:async()=>({success:true,data})};
    };
    for (const previous of [null, 'legacy-payout']) {
        await w.showCreatePgPayoutModal(booking.id, previous);
        await wait(() => !field('reviewed').disabled);
        if (!field('round-trip').checked || !field('rate-mode').disabled || !field('trail').textContent.includes('12.97160'))
            throw Error('manual review unavailable');
        field('amount').value = '975.50';
        field('notes').value = 'Trail and signed duty slip reviewed';
        const before = writes.length;
        await w.submitPgPayout();
        if (writes.length !== before) throw Error('unchecked review submitted');
        field('reviewed').click();
        await w.submitPgPayout();
        if (writes.length !== before + 1) throw Error('missing write');
        const [path, method, payload] = writes[before];
        if (method !== (previous ? 'PATCH' : 'POST') || path !== '/api/finance/payouts' + (previous ? '/' + previous : '') ||
            payload.round_trip_reviewed !== true || payload.rate_mode || payload.amount !== '975.50' ||
            payload.notes !== 'Trail and signed duty slip reviewed') throw Error('invalid manual amount or review');
    }
    document.body.dataset.result = 'passed';
})().catch(() => { document.body.dataset.result = 'failed'; });
</script></body>"""


if __name__ == "__main__":
    run(sys.argv[1])
