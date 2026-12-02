"""Snapshot-based calculations, independent of HTTP and database access."""
from datetime import date
from decimal import Decimal

D = Decimal


def total(rows, field):
    return sum((D(str(row.get(field) or 0)) for row in rows), D(0))


def interval_start(day, grain):
    month = day.month if grain == 'monthly' else ((day.month - 1) // 3 * 3 + 1 if grain == 'quarterly' else 1)
    return date(day.year, month, 1)


def shift(day, months):
    index = day.year * 12 + day.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def summarize(data, reference, period, grain='monthly', building=None):
    start = interval_start(period, grain)
    step = {'monthly': 1, 'quarterly': 3, 'yearly': 12}[grain]
    end = shift(start, step)
    rooms = [r for r in data['dim_room'] if not building or r['building_key'] == building]
    room_keys = {r['room_key'] for r in rooms}
    bills = [b for b in data['fact_billing'] if b['room_key'] in room_keys]
    bill_keys = {b['bill_key'] for b in bills}
    payments = [p for p in data['fact_payment'] if p['bill_key'] in bill_keys]
    selected = [b for b in bills if start <= b['billing_period_date'] < end]
    collected = [p for p in payments if start <= p['payment_date'] < end]
    overdue = [b for b in selected if b['due_date'] < reference and D(str(b['balance'])) > 0]
    leases = [l for l in data['dim_lease'] if l['room_key'] in room_keys and l['is_active']]
    states = ['OCCUPIED', 'AVAILABLE', 'RESERVED', 'MAINTENANCE', 'UNKNOWN']
    occupancy = [{'name': s.title(), 'value': sum(r['status'] == s for r in rooms)} for s in states]
    aging = [{'name': label, 'value': total([b for b in overdue if low <= (reference - b['due_date']).days <= high], 'balance')}
             for label, low, high in [('1–30 days', 1, 30), ('31–60 days', 31, 60), ('61–90 days', 61, 90), ('90+ days', 91, 999999)]]
    trend = []
    for i in range(5, -1, -1):
        lower = shift(start, -i * step)
        upper = shift(lower, step)
        label = lower.strftime('%b %Y') if grain == 'monthly' else (f'Q{(lower.month-1)//3+1} {lower.year}' if grain == 'quarterly' else str(lower.year))
        trend.append({'name': label, 'billed': total([b for b in bills if lower <= b['billing_period_date'] < upper], 'total_amount'),
                      'collected': total([p for p in payments if lower <= p['payment_date'] < upper], 'amount')})
    tenants = {t['tenant_key']: t for t in data['dim_tenant']}
    risk = []
    for key in {b['tenant_key'] for b in overdue}:
        records = [b for b in overdue if b['tenant_key'] == key]
        risk.append({'tenant_key': key, 'name': tenants.get(key, {}).get('full_name', 'Unknown tenant'),
                     'bills': len(records), 'balance': total(records, 'balance')})
    risk.sort(key=lambda r: (-r['balance'], r['name']))
    buildings = []
    for b in data['dim_building']:
        if building and b['building_key'] != building:
            continue
        subset = [r for r in rooms if r['building_key'] == b['building_key']]
        occupied = sum(bool(r['is_occupied']) for r in subset)
        buildings.append({'name': b['name'], 'occupied': occupied, 'rooms': len(subset),
                          'rate': occupied / len(subset) * 100 if subset else 0})
    return {'period_start': start, 'period_end': end, 'kpis': {
        'billed': total(selected, 'total_amount'), 'collected': total(collected, 'amount'),
        'outstanding': total(selected, 'balance'), 'overdue': total(overdue, 'balance'),
        'occupancy': sum(bool(r['is_occupied']) for r in rooms) / len(rooms) * 100 if rooms else 0,
        'active_tenants': len({l['tenant_key'] for l in leases}), 'rooms': len(rooms)},
        'trend': trend, 'occupancy': occupancy, 'aging': aging, 'buildings': buildings, 'risk': risk[:5]}
