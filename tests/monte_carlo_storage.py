"""Exercise all ten slots through HTTP, a restart and JSON restore on disposable data.

Run from the repository root with .venv/bin/python tests/monte_carlo_storage.py
and retain stdout as the verification artifact. No user database is opened.
"""
from decimal import Decimal as D
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.extensions import db
from retirement_demo import seed_demo
from test_retirement_monte_carlo import _entry
from test_m5_retirement import AS_OF


def exercise(folder):
    config = dict(TESTING=True, WTF_CSRF_ENABLED=False,
                  SQLALCHEMY_DATABASE_URI=f'sqlite:///{folder}/test.sqlite3',
                  RESTORE_STAGING_DIRECTORY=f'{folder}/staged', CURRENT_DATE_PROVIDER=lambda: AS_OF)
    app = create_app(config)
    with app.app_context():
        db.create_all()
        seed_demo('funded')
    client = app.test_client()
    base = '/retirement/monte-carlo'
    _, _, fields = _entry(client, current_age_years=50, withdrawal_start_age_years=52,
                          final_age_years=93, core_amount=D('42000'), terminal_legacy_target_amount=D('100000'),
                          equity_return_decimal=D('.05'), income_return_decimal=D('.02'),
                          alternatives_return_decimal=D('.02'), liquidity_return_decimal=D('.01'),
                          inflation_decimal=D('.025'))
    fields.update(resilience='legacy', flexible_amount='31455.75', equity_percent='50',
                  income_percent='30', liquidity_percent='10', alternatives_percent='10')
    start = perf_counter()
    url = client.post(base, data=fields).location
    assert client.get(url).status_code == 200
    token = parse_qs(urlsplit(url).query)['run'][0]
    duration = perf_counter() - start
    for i in range(1, 11):
        response = client.post(base+'/saved', data=dict(run=token, name=f'Run {i}', slot=i))
        assert response.status_code == 302
    saved = response.location
    path_url = saved + '?view=paths&path=1000'
    assert client.get(saved).status_code == 200  # consume the one-time save message
    original = client.get(path_url)
    assert original.status_code == 200
    # A failure after deleting the old row must roll back the entire replacement.
    with app.app_context(), db.engine.begin() as conn:
        conn.exec_driver_sql("CREATE TRIGGER fail_replacement BEFORE INSERT ON monte_carlo_snapshots "
                             "BEGIN SELECT RAISE(ABORT, 'synthetic write failure'); END")
    failed = client.post(base+'/saved', data=dict(run=token, slot=10, name='Failed',
                                                 previous=saved.split('/')[-1], replace='yes'))
    assert failed.status_code == 409
    assert client.get(path_url).data == original.data
    with app.app_context(), db.engine.begin() as conn:
        conn.exec_driver_sql("DROP TRIGGER fail_replacement")
    blob = client.get('/backup/export').data
    record = json.loads(blob)['tables']['monte_carlo_snapshots'][0]
    print(json.dumps(dict(seconds=round(duration,3), slots=10, years=43, paths=1000,
                          payload_bytes=len(record['payload_json']), paths_bytes=len(record['paths_text']),
                          backup_bytes=len(blob))), flush=True)
    with app.app_context():
        db.engine.dispose()
    client = create_app(config).test_client()
    start = perf_counter()
    assert client.get(path_url).data == original.data
    reopen = perf_counter() - start
    assert client.post(saved+'/delete', data={'confirm':'yes'}).status_code == 302
    assert client.get(saved).status_code == 404
    start = perf_counter()
    preview = client.post('/backup/preview', data={'backup_file':(BytesIO(blob),'demo.json')})
    assert preview.status_code == 200
    token = re.search(rb'name="restore_token"[^>]*value="([^"]+)"', preview.data)[1].decode()
    restored = client.post('/backup/restore', data=dict(restore_token=token, confirm_restore='yes'),
                           follow_redirects=True)
    assert b'Backup restored' in restored.data
    assert client.get(path_url).data == original.data
    print(json.dumps(dict(reopen_seconds=round(reopen,3), restore_seconds=round(perf_counter()-start,3),
                          replacement_rolled_back=True, restored_path_1000_matches=True)))


if __name__ == '__main__':
    with TemporaryDirectory(prefix='lt-mc-storage-') as folder:
        exercise(folder)
