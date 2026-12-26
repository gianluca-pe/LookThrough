"""Exercise signed runs through local storage, upgrades and restore.

Failures to prevent: saving a stale/tampered review, losing cents or dates,
overwriting same-day experiments, mutating the plan, depending on live sources,
crossing runs or allocations, partial writes, accepting corrupt compressed data,
or replaying an old result with a changed engine. Distributions must include
failed paths, discount at the right boundary and distinguish cuts from gaps.
"""
import json
from decimal import Decimal as D
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import select, text

from app.extensions import db
from app.models import CashBalanceCheckpoint
from app.services.backup import export_backup, validate_backup, restore_backup, BackupValidationError
from app.services.retirement_monte_carlo import compare_allocations
from test_retirement_monte_carlo import _entry, experiment_for, mix, pool
from test_two_tier_retirement import seed


MC = '/retirement/monte-carlo'
LIBRARY = MC + '/saved'
CASH = mix('0','0','100','0')


def test_annual_distributions_and_payment_boundaries(app):
    with app.app_context():
        portfolio, _, _ = seed('300')
        experiment, _, _ = experiment_for(portfolio, flexible='80', core_amount=D('60'))
    result = compare_allocations(dict(experiment, resilience='core'), CASH, path_count=3)
    fixed, adaptive, essential = result['analysis'][0]
    assert fixed['first'] == [0, 0, 3]
    assert fixed['cumulative'] == [0, 0, 3]
    assert fixed['median_gap'] == 40 and fixed['median_years'] == 1
    assert fixed['lifetime_paid'] == 160
    assert adaptive['median_gap'] is None and adaptive['lifetime_paid'] == 120
    assert adaptive['capital'][-1]['real']['p25'] == 0
    assert essential['capital'][-1]['real']['p75'] == 120
    assert all(sum(s['histogram']['counts']) == 3 for s in (fixed, adaptive, essential))
    assert adaptive['first_cut'] == 50 and adaptive['years_full'] == 0
    assert result['analysis'][0] == result['analysis'][1]


def test_locked_first_gap_is_real_and_discounted_at_opening(app):
    with app.app_context():
        portfolio, _, _ = seed('400')
        exp, _, _ = experiment_for(portfolio, flexible='0', core_amount=D('100'),
                                   withdrawal_start_age_years=51, inflation_decimal=D('.1'))
    exp['basis']['_inputs']['pools'] = [pool('locked', {'liquidity': D(400)}, 52)]
    stats = compare_allocations(exp, CASH, path_count=2)['analysis'][0][0]
    assert stats['first'] == [2, 0] and stats['cumulative'] == [2, 2]
    assert stats['median_gap'] == 100 and stats['locked_first'] == 2
    assert stats['lifetime_paid'] == 0


def run(client):
    _, _, fields = _entry(client)
    url = client.post(MC, data=dict(fields, flexible_amount='80.01', resilience='core',
                                   equity_percent='50', liquidity_percent='50')).location
    assert client.get(url).status_code == 200
    return url, parse_qs(urlsplit(url).query)['run'][0]


def test_archive_independent_of_live_review_and_roundtrip(app, client, monkeypatch):
    with app.app_context():
        seed('300')
        before = json.loads(export_backup())['tables']
    url, token = run(client)
    assert client.post(LIBRARY, data=dict(run=token+'x', name='Invalid')).status_code == 400
    error = client.post(LIBRARY, data=dict(run=token, name='  '))
    assert error.status_code == 422 and b'href="#name"' in error.data
    snapshots = [client.post(LIBRARY, data=dict(run=token, name=name, notes='<draft>')).location
                 for name in ('First', 'Second')]
    assert all(snapshots) and snapshots[0] != snapshots[1]
    with app.app_context():
        data = json.loads(export_backup())
        rows = data['tables'].pop('monte_carlo_snapshots')
        assert before.pop('monte_carlo_snapshots') == []
        assert len(rows) == 2 and before == data['tables']
        data['version'] = 11
        assert validate_backup(json.dumps(data).encode()).decoded_tables['monte_carlo_snapshots'] == []
        db.session.scalar(select(CashBalanceCheckpoint)).confirmed_balance_amount += D('10')
        db.session.commit()
        original = export_backup()
        damaged = json.loads(original)
        damaged['tables']['monte_carlo_snapshots'][0]['paths_text'] = 'broken'
        with pytest.raises(BackupValidationError):
            validate_backup(json.dumps(damaged).encode())
        restore_backup(validate_backup(original))
        assert json.loads(export_backup())['tables'] == json.loads(original)['tables']
    assert client.post(LIBRARY, data=dict(run=token, name='stale')).status_code == 409
    app.extensions.pop('monte_carlo_summaries')
    def replay(*args, **kwargs):
        pytest.fail('Historical analyses must not rerun.')
    monkeypatch.setattr('app.monte_carlo.comparison_steps', replay)
    monkeypatch.setattr('app.monte_carlo.inspect_path', replay)
    monkeypatch.setattr('app.monte_carlo.MODEL_VERSION', 'future')
    assert b'First' in client.get(LIBRARY).data
    item = snapshots[0]
    for view in ('overview', 'lifestyle', 'capital', 'risk', 'paths', 'assumptions'):
        page = client.get(item, query_string={'view':view, 'mix':1, 'strategy':1, 'path':1000})
        assert page.status_code == 200 and b'80.01' in page.data
        assert b'&lt;draft&gt;' in page.data
    assert client.get(item+'?view=paths&path=0').status_code == 422
    assert client.post(item+'/edit', data=dict(name='Renamed', notes='text')).status_code == 302
    assert b'Renamed' in client.get(item).data
    assert client.post(item+'/delete', data={}).status_code == 422
    assert client.post(item+'/delete', data={'confirm':'yes'}).status_code == 302
    assert client.get(item).status_code == 404
    assert client.get(snapshots[1]).status_code == 200


def test_archive_failed_write_and_csrf(app, client):
    with app.app_context():
        seed('300')
        db.session.execute(text("CREATE TRIGGER reject_run BEFORE INSERT ON monte_carlo_snapshots "
                                "BEGIN SELECT RAISE(ABORT, 'full'); END"))
        db.session.commit()
        before = json.loads(export_backup())['tables']
    _, token = run(client)
    data = dict(run=token, name='Not saved')
    assert client.post(LIBRARY, data=data).status_code == 409
    with app.app_context():
        assert json.loads(export_backup())['tables'] == before
    app.config['WTF_CSRF_ENABLED'] = True
    assert client.post(LIBRARY, data=data).status_code == 400


def test_ten_slots_explicit_replacement_and_stale_tab(app, client):
    with app.app_context():
        seed('300')
    _, token = run(client)
    def save(slot, **options):
        return client.post(LIBRARY, data=dict(run=token, slot=slot, name='Experiment', **options))
    first = save(1).location
    for slot in range(2, 11):
        assert save(slot).status_code == 302
    assert save(11).status_code == 422
    assert save(1).status_code == 422
    replace = dict(replace='yes', previous=first.split('/')[-1])
    assert save(1, **replace).status_code == 302
    assert client.get(first).status_code == 404
    assert save(1, **replace).status_code == 409
    with app.app_context():
        assert len(json.loads(export_backup())['tables']['monte_carlo_snapshots']) == 10


@pytest.mark.parametrize("change", ["unrelated", "cash", "slot"])
def test_cold_save_allows_another_writer_and_rechecks_sources_and_slot(
        app, client, database_path, monkeypatch, change):
    """A competing commit must neither block nor let stale results replace a slot."""
    from contextlib import closing
    import sqlite3
    from app import monte_carlo

    with app.app_context():
        seed('300')
    _, token = run(client)
    first = client.post(LIBRARY, data=dict(run=token, slot=1, name='Original'))
    previous = first.location.split('/')[-1]
    app.extensions.pop('monte_carlo_summaries')
    simulate = monte_carlo.comparison_steps
    writes = []

    def interleave(*args, **kwargs):
        steps = iter(simulate(*args, **kwargs))
        update = next(steps)
        # Independent real connection, with a short timeout to expose a held reservation.
        with closing(sqlite3.connect(database_path, timeout=0.1)) as other, other:
            other.execute('BEGIN IMMEDIATE')
            if change == 'cash':
                other.execute('UPDATE cash_balance_checkpoints SET confirmed_balance_amount = confirmed_balance_amount + 1000')
            elif change == 'slot':
                other.execute("UPDATE monte_carlo_snapshots SET id = ?, name = 'Newer' WHERE slot = 1", ('a' * 32,))
            else:
                other.execute('CREATE TABLE unrelated (id INTEGER PRIMARY KEY)')
        writes.append(change)
        yield update
        yield from steps

    monkeypatch.setattr(monte_carlo, 'comparison_steps', interleave)
    response = client.post(LIBRARY, data=dict(run=token, slot=1, previous=previous,
                                              replace='yes', name='Replacement'))
    assert writes == [change]
    assert response.status_code == (302 if change == 'unrelated' else 409)
    with app.app_context():
        row, = json.loads(export_backup())['tables']['monte_carlo_snapshots']
        assert row['name'] == {'unrelated': 'Replacement', 'cash': 'Original', 'slot': 'Newer'}[change]
        if change == 'cash':
            assert row['id'] == previous
