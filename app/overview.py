"""Minimal Overview and final setup review."""

from __future__ import annotations

from collections import Counter
from datetime import date

from flask import Blueprint, current_app, redirect, render_template, request, url_for

from app.classification_forms import ECONOMIC_ROLE_LABELS
from app.conventions import parse_iso_date
from app.services.portfolio_summary import build_portfolio_summary
from app.portfolio_views import reporting_view, value_breakdown_chart
from app.services.funding import build_funding_summary, funding_inputs
from app.services.relationships import (
    active_relationship_snapshots,
    relationship_attention_item,
)
from app.setup import _current_portfolio, _setup_progress, _setup_records
from app.setup_view_models import build_setup_view_model
from app.template_filters import money_amount


overview_blueprint = Blueprint("overview", __name__)


def _today() -> date:
    return current_app.config["CURRENT_DATE_PROVIDER"]()


def _as_of_date(portfolio) -> date:
    if request.args.get("as_of"):
        return parse_iso_date(request.args["as_of"])
    return portfolio.default_as_of_date or _today()


def _setup_state(portfolio):
    institutions, accounts = _setup_records(portfolio)
    position_count, values_started, cash_complete = _setup_progress(portfolio)
    return institutions, accounts, position_count, values_started, cash_complete


def _allocation_chart(summary) -> dict[str, object] | None:
    """Presentation payload for the allocation bar chart.

    Maps shared-summary rows to display percentages; computes nothing. The
    table beside the chart is the equivalent — the chart never carries a
    figure the table does not show.
    """

    if not summary["role_classified_denominator_amount"]:
        return None
    rows = [
        row
        for row in summary["role_allocation"]
        if row["included_reporting_amount"] or row["range_state"] is not None
    ]
    chart: dict[str, object] = {
        "labels": [ECONOMIC_ROLE_LABELS[row["code"]] for row in rows],
        "actual": [
            round(float(row["included_percentage"]) * 100, 1)
            if row["included_percentage"] is not None
            else 0
            for row in rows
        ],
    }
    if summary["allocation_targets_complete"] and summary[
        "allocation_target_calculation_complete"
    ]:
        chart["target_min"] = [
            round(float(row["target_minimum_decimal"]) * 100, 1) for row in rows
        ]
        chart["target_max"] = [
            round(float(row["target_maximum_decimal"]) * 100, 1) for row in rows
        ]
    return chart


@overview_blueprint.get("/overview")
def show() -> str:
    return _portfolio_page(reserves=False)


@overview_blueprint.get("/retirement/funding")
def funding() -> str:
    return _portfolio_page(reserves=True)


def _portfolio_page(*, reserves):
    portfolio = _current_portfolio()
    if portfolio is None:
        return redirect(url_for("setup.show"))
    _, accounts, position_count, _, _ = _setup_state(portfolio)
    if not accounts:
        return redirect(url_for("setup.show", step="accounts"))
    if position_count == 0:
        return redirect(url_for("positions.show_positions"))

    as_of_date = _as_of_date(portfolio)
    view = reporting_view(portfolio, as_of_date)
    summary = view["summary"]
    reporting_currency = summary["reporting_currency"]
    view["portfolio_name"] = portfolio.name
    if reserves:
        funding = build_funding_summary(portfolio, summary, as_of_date, reporting_currency=reporting_currency)
        return render_template(
            "retirement/funding.html", **view, funding=funding,
            funding_chart=_funding_chart(funding, reporting_currency),
        )

    _, retirement_alerts = funding_inputs(portfolio, as_of_date, reporting_currency)
    relationship_snapshots = active_relationship_snapshots(portfolio, as_of_date)
    relationship_attention_items = tuple(
        item
        for snapshot in relationship_snapshots
        if (item := relationship_attention_item(snapshot)) is not None
    )
    counts = Counter(item["kind"] for item in summary["actionable_attention_items"])
    categories = (
        ("Missing", counts["missing"]),
        ("Stale", counts["stale"]),
        ("Classification", counts["warning"]),
        ("Fixed deposits", counts["fixed_deposit"]),
        ("Accounts", len(relationship_attention_items)),
        ("Retirement", len(retirement_alerts)),
    )
    return render_template(
        "overview/index.html", **view,
        alert_counts=[(label, count) for label, count in categories if count],
        retirement_alerts=retirement_alerts,
        allocation_chart=_allocation_chart(summary),
        currency_chart=value_breakdown_chart(
            summary["reporting_totals_by_currency"],
            label_key="native_currency",
            reporting_currency=reporting_currency,
        ),
        relationship_snapshots=relationship_snapshots,
        relationship_attention_items=relationship_attention_items,
    )


def _funding_chart(funding, reporting_currency):
    funding_chart = None
    if funding['assessment']:
        rows = funding['assessment']['bucket_targets']
        percentages = rows[0]['current_percent'] is not None
        funding_chart = {
            'labels': ['Now · 3 years', 'Bridge · 7 years'],
            'unit': 'percent' if percentages else 'amount',
            'actual': [money_amount(row['current_percent'] if percentages else row['current_amount'], 1 if percentages else 2, currency=None if percentages else reporting_currency).replace(',', '') for row in rows],
            'required': [money_amount(row['required_percent'] if percentages else row['required_amount'], 1 if percentages else 2, currency=None if percentages else reporting_currency).replace(',', '') for row in rows],
            'actual_amounts': [money_amount(row['current_amount'], currency=reporting_currency).replace(',', '') for row in rows],
            'required_amounts': [money_amount(row['required_amount'], currency=reporting_currency).replace(',', '') for row in rows],
            # Keep the familiar 0–100% scale, extending it only when a spending
            # requirement exceeds all modelled capital. Never clip a shortfall.
            'maximum': str(max(100, *(row['required_percent'] for row in rows))) if percentages else None,
        }
    return funding_chart


@overview_blueprint.get("/setup/review")
def review() -> str:
    portfolio = _current_portfolio()
    if portfolio is None:
        return redirect(url_for("setup.show"))
    institutions, accounts, position_count, values_started, cash_complete = _setup_state(
        portfolio
    )
    if not accounts:
        return redirect(url_for("setup.show", step="accounts"))
    if position_count == 0:
        return redirect(url_for("positions.show_positions"))

    setup = build_setup_view_model(
        current_step="review",
        portfolio=portfolio,
        institutions=institutions,
        accounts=accounts,
        position_count=position_count,
        values_started=values_started,
        cash_complete=cash_complete,
    )
    summary = build_portfolio_summary(portfolio, _as_of_date(portfolio))
    return render_template(
        "setup/review.html",
        setup=setup,
        summary=summary,
        portfolio_name=portfolio.name,
    )


@overview_blueprint.route("/overview/rebalance", methods=["GET", "POST"])
def rebalance():
    from app.services.rebalance import choices, simulate

    portfolio = _current_portfolio()
    if portfolio is None:
        return redirect(url_for("setup.show"))
    view = reporting_view(portfolio, _as_of_date(portfolio))
    summary = view["summary"]
    options = choices(summary)
    blocked = None
    if view["reporting_currency_error"]:
        blocked = view["reporting_currency_error"]
    elif summary["total_missing_count"] or summary["included_reporting_amount"] is None:
        blocked = "Complete missing values and FX rates before simulating."
    elif not summary["allocation_target_calculation_complete"]:
        blocked = "Classify the remaining investments before simulating."
    elif summary["included_reporting_amount"] <= 0:
        blocked = "A positive portfolio value is required."
    fields = request.form if request.method == "POST" else {"source": request.args.get("source", "new")}
    result, errors, status = None, {}, 200
    if request.method == "POST":
        if fields.get("basis") != options["basis"]:
            blocked = "The portfolio or view has changed. Return to Overview and start a new simulation."
            status = 409
        elif not blocked:
            result, errors = simulate(portfolio, summary, options, fields)
        if status == 200 and (blocked or errors):
            status = 422
    return render_template("overview/rebalance.html", portfolio_name=portfolio.name,
                           summary=summary, options=options, fields=fields, errors=errors,
                           blocked=blocked, result=result, labels=ECONOMIC_ROLE_LABELS), status
