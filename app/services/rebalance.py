"""Read-only, reporting-value transfers between dated portfolio exposures."""
from decimal import Decimal
from hashlib import sha256
import json
import re

from app.decimal_policy import currency_places, exact_units
from app.models import ECONOMIC_ROLE_CODES, FIRE_BUCKET_CODES
from app.services.funding import build_funding_summary
from app.services.planning import compare_allocation_to_targets
from app.services.portfolio_summary import _allocation_summary, _reporting_breakdown

ZERO = Decimal(0)


def _index(holdings, cash):
    rows = {f"p{r['registration_id']}": r for r in holdings}
    rows.update({f"c{r['account_id']}-{r['native_currency']}": r for r in cash})
    return rows


def choices(summary):
    """Stable identifiers keep same-named positions in different accounts distinct."""
    rows = _index(summary['holdings'], summary['cash_balances'])
    sources, destinations, upcoming = {}, {}, {}
    for key, row in rows.items():
        deposit = row.get('fixed_deposit')
        if deposit and deposit['is_term_liquidity']:
            upcoming[key] = row
            continue
        if row['accessible_reporting_amount'] and row['accessible_reporting_amount'] > 0:
            sources[key] = row
        if (not deposit and row['portfolio_share_decimal'] > 0 and row['present_access_decimal'] > 0
                and (key.startswith('c') or row['role_weights'])):
            destinations[key] = row
    basis = json.dumps([summary['as_of_date'], summary['reporting_currency'], rows,
                        summary['role_allocation']], default=str, sort_keys=True)
    return dict(sources=sources, destinations=destinations, upcoming=upcoming,
                basis=sha256(basis.encode()).hexdigest())


def _amount(value, currency):
    if not re.fullmatch(r'[0-9]{1,19}(?:\.[0-9]{1,12})?', value):
        raise ValueError("Enter a positive amount using digits and a decimal point.")
    amount = Decimal(value)
    exact_units(amount, currency_places(currency))
    if amount <= 0:
        raise ValueError("Enter an amount greater than zero.")
    return amount


def simulate(portfolio, summary, options, fields):
    currency = summary['reporting_currency']
    source = fields.get('source')
    destinations = options['destinations']
    errors = {}
    moves = []
    if source != 'new' and source not in options['sources']:
        errors['source'] = 'Choose fresh money or an accessible source on this date.'
    used = set()
    for index in range(1, 4):
        target_key, amount_key = f'to{index}', f'amount{index}'
        target = fields.get(target_key, '')
        raw = fields.get(amount_key, '').strip()
        if not target and not raw:
            continue
        if target == source:
            errors[target_key] = 'Choose a different destination from the source.'
        elif target in used:
            errors[target_key] = 'Combine amounts for the same destination on one line.'
        elif target not in destinations and target != 'custom':
            errors[target_key] = 'Choose a destination.'
        if target == 'custom':
            if fields.get('location') not in destinations:
                errors['location'] = 'Choose an account and currency for this investment.'
            if fields.get('role') not in ECONOMIC_ROLE_CODES:
                errors['role'] = 'Choose an allocation role.'
            if fields.get('bucket') not in FIRE_BUCKET_CODES:
                errors['bucket'] = 'Choose a funding bucket.'
        used.add(target)
        try:
            moves.append((target, _amount(raw, currency)))
        except ValueError as error:
            errors[amount_key] = str(error)
    if not moves and not errors:
        errors['to1'] = 'Choose a destination and enter an amount.'
    if errors:
        order = ['source', 'to1', 'amount1', 'to2', 'amount2', 'to3', 'amount3', 'location', 'role', 'bucket']
        return None, {key: errors[key] for key in order if key in errors}
    moved = sum((amount for _, amount in moves), ZERO)
    if source != 'new' and moved > options['sources'][source]['accessible_reporting_amount']:
        return None, {'source': 'The combined amounts exceed the accessible value. Reduce the amounts or change the source.'}

    holdings = [dict(row) for row in summary['holdings']]
    cash = [dict(row) for row in summary['cash_balances']]
    rows = _index(holdings, cash)
    if source != 'new':
        rows[source]['included_reporting_amount'] -= moved
        rows[source]['accessible_reporting_amount'] -= moved
    for target, amount in moves:
        if target == 'custom':
            location = rows[fields['location']]
            row = dict(institution_name=location['institution_name'], native_currency=location['native_currency'],
                       account_id=location['account_id'], present_access_decimal=location['present_access_decimal'],
                       fixed_deposit=None, fire_bucket_code=fields['bucket'], status='current',
                       role_weights=[dict(code=fields['role'], weight_decimal=Decimal(1))],
                       included_reporting_amount=ZERO, accessible_reporting_amount=ZERO,
                       term_liquidity_reporting_amount=ZERO, reporting_amount=amount)
            holdings.append(row)
        else:
            row = rows[target]
        row['included_reporting_amount'] += amount
        row['accessible_reporting_amount'] += amount * row['present_access_decimal']

    # Only the included and accessible overlays are simulated. No fabricated
    # quantities, native prices, ledger postings or new valuation evidence.
    allocation = _allocation_summary(holdings, cash)
    total = summary['included_reporting_amount'] + (moved if source == 'new' else ZERO)
    targets = compare_allocation_to_targets(portfolio.id, allocation['role_allocation'],
        denominator=allocation['role_classified_denominator_amount'], calculation_complete=True)
    after = dict(summary, **allocation)
    after.update(holdings=holdings, cash_balances=cash, included_reporting_amount=total)
    def funding(data):
        return build_funding_summary(portfolio, data, summary['as_of_date'], reporting_currency=currency)
    def grouped(key):
        # Every input is valued. Grouping uses the included reporting overlay.
        return _reporting_breakdown(holdings + cash, key_name=key, label_name=key)
    def changes(before, projected, key):
        original = {row[key]: row['included_reporting_amount'] for row in before}
        return [(r[key], original[r[key]], r['included_reporting_amount']) for r in projected]

    buckets = changes(summary['bucket_allocation'], allocation['bucket_allocation'], 'code')
    buckets.append(('Cash', summary['role_cash_amount'], allocation['role_cash_amount']))
    buckets.append(('Unassigned', summary['bucket_unclassified_investment_amount'],
                    allocation['bucket_unclassified_investment_amount']))
    return dict(total=total, moved=moved, moves=moves, fresh=source == 'new',
                roles=list(zip(summary['role_allocation'], targets['role_allocation'])),
                currencies=changes(summary['reporting_totals_by_currency'], grouped('native_currency'), 'native_currency'),
                institutions=changes(summary['reporting_totals_by_institution'], grouped('institution_name'), 'institution_name'),
                buckets=buckets, before=funding(summary), after=funding(after)), {}
