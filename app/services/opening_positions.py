"""Atomic registration of holdings already owned at the opening date."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select

from app.decimal_policy import require_precision
from app.extensions import db
from app.models import Account, Instrument, PositionRegistration, Posting, Transaction
from app.services.ledger_writes import ledger_write
from app.services.valuation import StatementValueValidationError, record_statement_value


class OpeningPositionError(ValueError):
    def __init__(self, field: str, message: str):
        super().__init__(message)
        self.field = field


def save_opening_position(
    *, portfolio_id: int, account_id: int, instrument_id: int | None,
    valuation_currency_code: str, tracking_mode: str, effective_date: date,
    opening_quantity: Decimal | None, statement_value: Decimal | None,
    new_instrument_name: str | None, ticker_or_isin: str | None, instrument_type: str,
) -> PositionRegistration:
    """Recheck the validated selection and commit its opening evidence together."""
    with ledger_write(OpeningPositionError, "account_id"):
        account = db.session.get(Account, account_id)
        if not account or account.portfolio_id != portfolio_id or not account.is_active:
            raise OpeningPositionError("account_id", "Choose an active account in this portfolio.")

        if instrument_id is None:
            if not new_instrument_name:
                raise OpeningPositionError("new_instrument_name", "New instrument name is required.")
            instrument = Instrument(
                portfolio_id=portfolio_id, name=new_instrument_name, ticker_or_isin=ticker_or_isin or None,
                instrument_type=instrument_type, valuation_currency_code=valuation_currency_code,
                is_active=True,
            )
            db.session.add(instrument)
            db.session.flush()
        else:
            instrument = db.session.get(Instrument, instrument_id)
            if not instrument or instrument.portfolio_id != portfolio_id or not instrument.is_active:
                raise OpeningPositionError("instrument_id", "Choose an active instrument in this portfolio.")
            if instrument.valuation_currency_code != valuation_currency_code:
                raise OpeningPositionError("instrument_id", "The instrument currency changed. Review the holding again.")
            duplicate = db.session.scalar(select(PositionRegistration.id).filter_by(
                account_id=account_id, instrument_id=instrument_id))
            if duplicate is not None:
                raise OpeningPositionError("instrument_id", "This position is already registered for the account.")

        registration = PositionRegistration(
            account_id=account_id, instrument_id=instrument.id,
            tracking_mode=tracking_mode, opening_date=effective_date,
        )
        db.session.add(registration)
        db.session.flush()
        if tracking_mode == "transaction_tracked":
            require_precision(opening_quantity, 6, OpeningPositionError, "opening_quantity")
            if opening_quantity <= 0:
                raise OpeningPositionError("opening_quantity", "Opening quantity must be greater than zero.")
            transaction = Transaction(
                portfolio_id=portfolio_id, transaction_type="opening_balance",
                effective_date=effective_date, status="posted",
            )
            db.session.add(transaction)
            db.session.flush()
            db.session.add(Posting(
                transaction_id=transaction.id, account_id=account_id, posting_kind="instrument",
                instrument_id=instrument.id, currency_code=instrument.valuation_currency_code,
                quantity_delta=opening_quantity,
            ))
        else:
            try:
                record_statement_value(
                    portfolio_id=portfolio_id, registration_id=registration.id,
                    effective_date=effective_date, native_value_amount=statement_value,
                    currency_code=instrument.valuation_currency_code, commit=False,
                )
            except StatementValueValidationError as error:
                raise OpeningPositionError("statement_value", str(error)) from error
        db.session.commit()
        return registration
