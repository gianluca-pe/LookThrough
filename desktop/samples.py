"""Create two independent practice portfolios, once, outside the application."""
from datetime import date
from decimal import Decimal as D
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy.engine import URL

from app import create_portfolio_app
from app.extensions import db
from app.models import (
    Account, AllocationTarget, CashBalanceCheckpoint, FxRate, Institution,
    Instrument, InstrumentClassification, Portfolio, PositionRegistration,
    Posting, Price, Transaction,
)
from app.services.local_databases import create_database
from app.services.retirement_plans import save_income, save_plan

DAY = date(2026, 8, 30)
OPENING = date(2026, 8, 1)


def populate(gaps):
    portfolio = Portfolio(
        name="Harbour · Sample portfolio", reporting_currency_code="USD",
        annual_spending_amount=D("60000"), annual_spending_currency_code="USD",
        annual_inflation_decimal=D(".025"), default_as_of_date=DAY,
    )
    db.session.add(portfolio)
    db.session.flush()
    pid = portfolio.id
    bank = Institution(portfolio_id=pid, name="Harbour Bank")
    db.session.add(bank)
    db.session.flush()
    account = Account(
        portfolio_id=pid, institution_id=bank.id, name="Investments",
        account_type="brokerage", default_currency_code="USD", is_multicurrency=True,
        cash_tracking_mode="separate_cash", portfolio_share_decimal=D("1"),
        present_access_decimal=D("1"), relationship_eligible=True, is_active=True,
    )
    db.session.add(account)
    db.session.flush()
    db.session.add(CashBalanceCheckpoint(
        account_id=account.id, currency_code="USD", effective_date=OPENING,
        confirmed_balance_amount=D("20000" if gaps else "80000"),
    ))
    for name, ticker, role, bucket, units in (
        ("Global shares", "GLSH", "equity", "growth", "10000"),
        ("Small company shares", "SCSH", "equity", "growth", "3650"),
        ("Government bonds", "GOVB", "income", "bridge", "5000"),
        ("Short duration bonds", "SDBD", "income", "now", "850"),
    ):
        currency = "EUR" if gaps and ticker == "GOVB" else "USD"
        fund = Instrument(
            portfolio_id=pid, name=name, ticker_or_isin=ticker, instrument_type="etf",
            valuation_currency_code=currency, fire_bucket_code=bucket, is_active=True,
        )
        db.session.add(fund)
        db.session.flush()
        db.session.add(InstrumentClassification(
            instrument_id=fund.id, economic_role_code=role,
            weight_decimal=D("1"), effective_date=OPENING,
        ))
        db.session.add(PositionRegistration(
            account_id=account.id, instrument_id=fund.id,
            tracking_mode="transaction_tracked", opening_date=OPENING,
        ))
        db.session.add(Transaction(
            portfolio_id=pid, transaction_type="opening_balance", effective_date=OPENING,
            postings=[Posting(account_id=account.id, posting_kind="instrument",
                              instrument_id=fund.id, currency_code=currency,
                              quantity_delta=D(units))],
        ))
        if gaps and ticker == "SCSH":
            continue
        db.session.add(Price(
            instrument_id=fund.id, currency_code=currency,
            effective_date=OPENING if gaps and ticker == "GLSH" else DAY,
            price_amount=D("75" if gaps else "100"),
        ))
    if gaps:
        db.session.add(FxRate(base_currency_code="EUR", quote_currency_code="USD",
                              effective_date=OPENING, quote_per_base_amount=D("1.125")))
    for role, low, high in (("equity", ".55", ".65"), ("income", ".25", ".35"),
                            ("liquidity", ".05", ".1"), ("alternatives", "0", ".1")):
        db.session.add(AllocationTarget(portfolio_id=pid, asset_role_code=role,
                                        minimum_decimal=D(low), maximum_decimal=D(high)))
    save_plan(pid, dict(
        base_date=DAY, currency_code="USD", planning_mode="affordability",
        legacy_value_basis="today", spending_policy="full_budget",
        current_age_years=50, withdrawal_start_age_years=52, final_age_years=93,
        core_amount=D("42000"), flexible_amount=D("18000"),
        core_inflation_decimal=D(".025"), flexible_inflation_decimal=D(".025"),
        equity_return_decimal=D(".05"), income_return_decimal=D(".02"),
        liquidity_return_decimal=D(".01"), alternatives_return_decimal=D(".02"),
        terminal_legacy_target_amount=D("100000"), terminal_legacy_target_currency_code="USD",
    ), confirmed=True)
    save_income(pid, dict(name="Sample pension", annual_amount=D("12000"),
                          currency_code="USD", start_date=date(2043, 8, 30),
                          inflation_decimal=D(".02")))
    db.session.commit()


def prepare_samples(folder: Path):
    marker = folder / ".samples-created"
    if marker.exists():
        return
    for stem, gaps in (("A - Complete", False), ("B - Missing and stale", True)):
        target = folder / (stem + ".sqlite3")
        if target.exists() or target.is_symlink():
            continue
        with TemporaryDirectory(dir=folder, prefix=".sample-") as stage:
            path = Path(stage) / create_database(Path(stage), stem)
            application = create_portfolio_app({
                "INSTANCE_PATH": stage,
                "SQLALCHEMY_DATABASE_URI": URL.create("sqlite", database=str(path)),
            })
            with application.app_context():
                try:
                    populate(gaps)
                finally:
                    db.session.remove()
                    db.engine.dispose()
            os.link(path, target)
    marker.touch(exist_ok=False)
