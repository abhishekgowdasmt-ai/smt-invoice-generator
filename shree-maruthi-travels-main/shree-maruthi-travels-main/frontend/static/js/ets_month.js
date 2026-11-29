'use strict';

const etsMonthMoney = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' });
const etsMonthAmount = value => value == null ? '—' : etsMonthMoney.format(value);
let etsMonthRevision = 0;

async function loadEtsMonth() {
    const input = document.getElementById('ets-month');
    if (!input) return;
    if (!input.value) {
        const parts = new Intl.DateTimeFormat('en', {
            year: 'numeric', month: '2-digit', timeZone: 'Asia/Kolkata'
        }).formatToParts(new Date());
        input.value = parts.find(p => p.type === 'year').value + '-' + parts.find(p => p.type === 'month').value;
    }
    const query = new URLSearchParams({ month: input.value, branch: etsBranch() });
    const revision = ++etsMonthRevision;
    const status = document.getElementById('ets-month-status');
    const results = document.getElementById('ets-month-results');
    results.replaceChildren();
    status.textContent = 'Loading monthly accounts…';
    try {
        const res = await fetch('/api/ets/monthly?' + query, { credentials: 'same-origin' });
        const body = await res.json();
        if (revision !== etsMonthRevision) return;
        if (!res.ok || !body.success) throw new Error(body.message || 'Monthly accounts could not be loaded.');
        const data = body.data;
        status.textContent = data.entries_available ? '' : 'Monthly entries and allocations are unavailable on this database.';
        const action = (label, fn) => {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-secondary';
            button.textContent = label;
            button.onclick = fn;
            button.disabled = !data.entries_available;
            return button;
        };
        etsMonthTable(results, 'Contracts', ['Company / route', 'Agreed package', 'Agreed driver pay', 'Basis',
            'Revenue', 'Driver pay', 'Allocated costs', 'Balance after allocations', ''],
            data.contracts.map(c => [c.company + ' / ' + c.route, etsMonthAmount(c.agreed_package),
                etsMonthAmount(c.agreed_driver_pay), c.allocation_review ? 'Review cost allocations' : c.basis,
                etsMonthAmount(c.revenue), etsMonthAmount(c.driver_pay), etsMonthAmount(c.allocated_cost),
                etsMonthAmount(c.contribution), action('Enter amounts', () => openEtsEntry(data, [c]))]));
        etsMonthTable(results, 'Company totals', ['Company', 'Contracts', 'Contracts pending review', 'Balance after allocations'],
            data.companies.map(c => [c.company, c.contracts, c.pending, etsMonthAmount(c.contribution)]));
        etsMonthTable(results, 'Vehicle use on completed duties',
            ['Company / route', 'Vehicle', 'Trips', 'Service days', 'Recorded hours'],
            data.utilization.map(v => [v.company + ' / ' + v.route, v.registration || v.vehicle_id,
                v.trips, v.service_days, v.recorded_hours ?? '—']));
        etsMonthTable(results, 'Branch cost records', ['Date', 'Source / vehicle', 'Description', 'Status',
            'Recorded cost', 'Unallocated', ''], data.costs.map(cost => {
            const eligible = data.contracts.filter(c => c.branch === cost.branch &&
                (!cost.company || cost.company === c.company_id) && cost.day >= c.active_from &&
                (!c.active_until || cost.day <= c.active_until));
            return [cost.day, cost.vehicle || cost.kind, cost.description, cost.status,
                etsMonthAmount(cost.cost), etsMonthAmount(cost.unallocated), eligible.length && cost.cost != null
                    ? action('Allocate', () => openEtsEntry(data, eligible, cost)) : '—'];
        }));
    } catch (error) {
        if (revision === etsMonthRevision) status.textContent = error.message || 'Monthly accounts could not be loaded.';
    }
}

function etsMonthTable(parent, title, columns, rows) {
    const heading = document.createElement('h4');
    heading.textContent = title;
    parent.append(heading);
    const table = document.createElement('table');
    parent.append(table);
    const header = table.createTHead().insertRow();
    for (const column of columns) {
        const cell = document.createElement('th');
        cell.scope = 'col';
        cell.textContent = column;
        header.append(cell);
    }
    const body = table.createTBody();
    if (!rows.length) {
        const cell = body.insertRow().insertCell();
        cell.colSpan = columns.length;
        cell.textContent = 'No records for this month.';
    }
    for (const values of rows) {
        const row = body.insertRow();
        for (const value of values) {
            const cell = row.insertCell();
            if (value instanceof Node) cell.append(value);
            else cell.textContent = value;
        }
    }
}

function openEtsEntry(data, contracts, cost) {
    const dialog = document.getElementById('ets-entry-dialog');
    const form = document.getElementById('ets-entry-form');
    const fields = form.elements;
    const error = document.getElementById('ets-entry-error');
    form.reset();
    error.textContent = '';
    document.getElementById('ets-entry-heading').textContent = cost ? 'Allocate actual cost' : 'Monthly contract amounts';
    document.getElementById('ets-entry-source').textContent = data.month + (cost ? ' · ' + cost.description : '');
    fields.contract.replaceChildren(...contracts.map(c => new Option(c.company + ' / ' + c.route, c.id)));
    for (const name of ['revenue', 'driver_pay', 'amount']) {
        const show = name === 'amount' ? Boolean(cost) : !cost;
        fields[name].disabled = !show;
        fields[name].closest('label').hidden = !show;
    }
    if (cost) {
        fields.amount.max = cost.cost;
        fields.contract.onchange = () => { fields.amount.value = cost.shares[fields.contract.value] ?? ''; };
        fields.contract.onchange();
    } else {
        const c = contracts[0];
        fields.contract.onchange = null;
        fields.revenue.value = c.revenue ?? '';
        fields.driver_pay.value = c.driver_pay ?? '';
    }
    const save = form.querySelector('[type=submit]');
    save.disabled = false;
    form.onsubmit = async event => {
        event.preventDefault();
        if (save.disabled) return;
        save.disabled = true;
        const payload = Object.fromEntries(new FormData(form));
        payload.kind = cost ? cost.kind : 'terms';
        if (cost) payload.source_id = cost.id;
        try {
            const res = await fetch('/api/ets/contracts/' + fields.contract.value + '/months/' + data.month, {
                method: 'PUT', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            const body = await res.json();
            if (!res.ok || !body.success) throw new Error(body.message || 'Entry could not be saved.');
            dialog.close();
            await loadEtsMonth();
        } catch (err) {
            error.textContent = err.message || 'Entry could not be saved.';
        } finally {
            save.disabled = false;
        }
    };
    dialog.showModal();
}
