"""Shared date-specific reporting controls and chart presentation."""
from flask import request

from app.conventions import normalize_currency_code
from app.services.fx_reference import reporting_choices
from app.services.portfolio_summary import build_portfolio_summary


def reporting_view(portfolio, as_of_date):
    choices = reporting_choices(portfolio, as_of_date)
    currency, error, raw = _reporting_currency(portfolio, choices)
    return dict(
        summary=build_portfolio_summary(portfolio, as_of_date, reporting_currency=currency),
        reporting_currency_choices=choices,
        reporting_currency_error=error,
        reporting_currency_input=raw,
    )


def _reporting_currency(portfolio, choices) -> tuple[str, str | None, str]:
    raw = request.args.get("ccy")
    if not raw:
        return portfolio.reporting_currency_code, None, portfolio.reporting_currency_code
    try:
        selected = normalize_currency_code(raw, field_name="Reporting currency")
        if selected not in choices:
            raise ValueError("Choose a currency used by your accounts or holdings, or your saved reporting currency.")
    except (TypeError, ValueError) as exc:
        return portfolio.reporting_currency_code, str(exc), raw
    return selected, None, selected


def value_breakdown_chart(
    rows: list[dict[str, object]],
    *,
    label_key: str,
    reporting_currency: str,
) -> dict[str, object] | None:
    """Map exact shared-summary totals to a presentation-only chart payload."""

    known = [row for row in rows if row["included_reporting_amount"] is not None]
    if not known:
        return None
    return {
        "labels": [row[label_key] for row in known],
        "values": [
            round(float(row["included_reporting_amount"]), 2) for row in known
        ],
        "percentages": [
            round(float(row["included_percentage"]) * 100, 1)
            if row["included_percentage"] is not None
            else None
            for row in known
        ],
        "currency": reporting_currency,
    }
