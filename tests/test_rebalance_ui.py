"""End-to-end form submissions using only disposable positions."""
from datetime import date
from decimal import Decimal
import re

import pytest
from app.extensions import db
from test_m5_funding import _portfolio_account, _cash, _position

URL = '/overview/rebalance?as_of=2026-08-29&ccy=USD'


@pytest.fixture
def portfolio(app):
    with app.app_context():
        book, account = _portfolio_account()
        _cash(account, '1000')
        _position(book, account, name='Balanced', amount='10000', bucket='growth',
                  roles={'equity': '.6', 'income': '.4'})
        _position(book, account, name='Bonds', amount='5000', bucket='bridge', roles={'income': '1'})
        _position(book, account, name='Deposit', amount='2000', bucket='now', roles={'liquidity': '1'},
                  maturity_date=date(2026, 9, 10))
        db.session.commit()


def form(client, url=URL):
    page = client.get(url)
    assert page.status_code == 200
    basis = re.search(r'name="basis" value="([^"]+)"', page.text)[1]
    return dict(basis=basis, source='p1', to1='p2', amount1='1000')


def test_switch_split_and_cash(client, portfolio):
    fields = form(client)
    page = client.post(URL, data=dict(fields, to2='c1-USD', amount2='500'))
    assert page.status_code == 200
    for code, amount in [('equity','5,100.00'), ('income','9,400.00'), ('liquidity','3,500.00')]:
        assert amount in page.text.split(f'id="after-{code}"')[1].split('</td>')[0]
    assert form(client) == fields
    assert client.post(URL, data=dict(fields, source='new', amount1='500')).text.count('18,500.00') >= 1


def test_maturity_and_stale_form(client, portfolio):
    fields = form(client)
    assert client.post(URL, data=dict(fields, source='p3')).status_code == 422
    future = URL.replace('08-29', '09-10')
    after = client.post(future, data=dict(form(client, future), source='p3', amount1='2000'))
    assert after.status_code == 200 and '18,000.00' in after.text
    assert client.post(future, data=fields).status_code == 409


@pytest.mark.parametrize('changes', [dict(to1='p1'), dict(to1='p3'), dict(amount1='0.001'),
    dict(amount1='NaN'), dict(amount1='-2'), dict(to1='c9-JPY'),
    dict(to2='c1-USD',amount2='9500'), dict(source='c1-USD',amount1='1001')])
def test_reject_invalid_moves(client, portfolio, changes):
    result = client.post(URL, data=dict(form(client), **changes))
    assert result.status_code == 422
    assert 'aria-invalid="true"' in result.text and 'autofocus' in result.text
    assert 'id="after-equity"' not in result.text
