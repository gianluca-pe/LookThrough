"""Failure cases for paired retirement resilience.

Avoid using future market draws, resetting the recovery counter too late,
restoring multiple levels at once, or cutting during accumulation. Distinguish
voluntary cuts from failed payments. Respect locks, obligations, future income,
inflation and the optional legacy reserve. Never leak state between paths,
mixes or cached reports. Zero Flexible must have no artificial cuts.
"""
from copy import deepcopy
from datetime import date
from decimal import Decimal as D
from urllib.parse import parse_qs, urlparse

from app.extensions import db
from app.services.retirement_monte_carlo import compare_allocations, inspect_path
from app.services.retirement_plans import save_income
from test_retirement_monte_carlo import _entry, experiment_for, mix, pool, ZERO
from test_two_tier_retirement import seed, income_data


CASH = mix('0', '0', '100', '0')


def test_priority_changes_only_adaptive_decisions_and_preserves_source(app):
    with app.app_context():
        portfolio, _, _ = seed('300')
        experiment, _, _ = experiment_for(portfolio, flexible='80', core_amount=D('60'))
    original = deepcopy(experiment)
    baseline = compare_allocations(experiment, CASH, path_count=3)
    for priority, level, closing in [('core', 50, 0), ('legacy', 0, 120)]:
        selected = {**experiment, 'resilience': priority}
        result = compare_allocations(selected, CASH, path_count=3)
        assert result['allocations'] == baseline['allocations']
        current, other = result['resilience']['mixes']
        assert current == other
        assert [s['core']['count'] for s in current['strategies']] == [0, 3, 3]
        assert [s['goal']['count'] for s in current['strategies']] == [0, 3 if closing else 0, 3]
        assert current['rescued'] == current['cut']['count'] == 3
        assert current['restored']['count'] == 0
        assert current['median_streak'] == 3
        assert current['strategies'][1]['flexible_share'] == D(level) / 100
        rows = inspect_path(selected, CASH, 1)[0]['resilience_years']
        assert [row['level'] for row in rows] == [level] * 3
        assert rows[-1]['adaptive_end'] == closing
        assert rows[-1]['core_only_end'] == 120
    assert experiment == original


def test_cut_immediately_restore_one_step_after_two_reviews_without_foresight(app, monkeypatch):
    with app.app_context():
        portfolio, _, _ = seed('600')
        experiment, _, _ = experiment_for(portfolio, flexible='40', core_amount=D('60'),
                                           final_age_years=56, terminal_legacy_target_amount=D(0))
    experiment['resilience'] = 'core'
    draws = [dict(ZERO, liquidity=D('-.2')), dict(ZERO, liquidity=D('.5'))] + [ZERO] * 4
    monkeypatch.setattr('app.services.retirement_monte_carlo.return_path', lambda *args: tuple(draws))
    rows = inspect_path(experiment, CASH, 1)[0]['resilience_years']
    assert [r['level'] for r in rows] == [100, 50, 50, 75, 75, 100]
    summary = compare_allocations(experiment, CASH, path_count=2)['resilience']['mixes'][0]
    assert summary['restored']['count'] == 2
    assert summary['median_streak'] == 4
    assert summary['strategies'][1]['flexible_share'] == D('.75')
    draws[2] = dict(ZERO, liquidity=D('-.4'))
    changed = inspect_path(experiment, CASH, 1)[0]['resilience_years']
    assert [r['level'] for r in changed[:4]] == [100, 50, 50, 50]


def test_locked_capital_cannot_cover_today_but_unlocks_for_future_reviews(app):
    with app.app_context():
        portfolio, _, _ = seed('400')
        experiment, _, _ = experiment_for(portfolio, flexible='40', core_amount=D('60'))
    experiment['resilience'] = 'legacy'
    basis = experiment['basis']
    basis['_inputs']['pools'] = [pool('cash', {'liquidity': D(100)}),
                                 pool('locked', {'liquidity': D(300)}, 51)]
    assert inspect_path(experiment, CASH, 1)[0]['resilience_years'][0]['level'] == 100
    basis['opening_negative_cash_amount'] = D(50)
    rows = inspect_path(experiment, CASH, 1)[0]['resilience_years']
    assert [r['level'] for r in rows] == [0, 0, 25]
    assert rows[0]['adaptive_gap'] == rows[0]['core_only_gap'] == 10


def test_income_inflation_and_working_years_in_remaining_budget(app):
    with app.app_context():
        portfolio, _, _ = seed('110')
        save_income(portfolio.id, income_data(annual_amount=D('121'), start_date=date(2028, 8, 30)))
        db.session.commit()
        experiment, _, _ = experiment_for(portfolio, flexible='40', core_amount=D('60'),
                                           withdrawal_start_age_years=51, inflation_decimal=D('.1'),
                                           terminal_legacy_target_amount=D(0))
    experiment['resilience'] = 'core'
    rows = inspect_path(experiment, CASH, 1)[0]['resilience_years']
    assert [(r['age'], r['level'], r['paid']) for r in rows] == [(51, 100, 44), (52, 100, D('48.4'))]


def test_zero_flexible_no_cuts_or_undefined_denominators(app):
    with app.app_context():
        portfolio, _, _ = seed('100')
        experiment, _, _ = experiment_for(portfolio, flexible='0')
    experiment['resilience'] = 'core'
    summary = compare_allocations(experiment, CASH, path_count=2)['resilience']['mixes'][0]
    assert summary['cut']['count'] == 0
    assert summary['median_streak'] is None and summary['restored'] is None
    assert all(s['flexible_share'] is None for s in summary['strategies'])
    assert [s['core']['count'] for s in summary['strategies']] == [0, 0, 0]


def test_signed_resilience_reports_and_cache_are_isolated(app, client):
    with app.app_context():
        seed('300')
    _, _, fields = _entry(client)
    url = '/retirement/monte-carlo'
    fields['flexible_amount'] = '80'
    bad = client.post(url, data={**fields, 'resilience': 'unknown'})
    assert bad.status_code == 422 and b'href="#resilience"' in bad.data
    for choice in ('core', 'legacy', 'fixed'):
        response = client.post(url, data={**fields, 'resilience': choice})
        assert response.status_code == 302
        token = parse_qs(urlparse(response.location).query)['run'][0]
        for page in (client.get(response.location), client.get(url + '/details', query_string={'run': token})):
            assert page.status_code == 200
            assert (b'id="mc-resilience"' in page.data) == (choice != 'fixed')
            if choice != 'fixed':
                assert f'data-priority="{choice}"'.encode() in page.data
    assert len(app.extensions['monte_carlo_summaries'][0]) == 3


def test_core_only_ignores_discretionary_allowance_without_javascript(app, client):
    with app.app_context():
        seed('300')
    _, page, fields = _entry(client)
    assert b'<option selected value="core">Adaptive lifestyle</option>' in page.data
    url = '/retirement/monte-carlo'
    def submit(mode, amount):
        response = client.post(url, data=dict(fields, resilience=mode, flexible_amount=amount))
        assert response.status_code == 302
        return client.get(response.location).get_data(as_text=True)
    essentials = submit('core_only', '80')
    assert 'Core only' in essentials and 'Annual Flexible tested: <strong>USD 0.00' in essentials
    assert 'id="mc-resilience"' not in essentials
    submit('fixed', '0')
    assert len(app.extensions['monte_carlo_summaries'][0]) == 1
    full = submit('fixed', '80')
    assert 'Full fixed lifestyle' in full and 'Annual Flexible tested: <strong>USD 80.00' in full
    assert len(app.extensions['monte_carlo_summaries'][0]) == 2
