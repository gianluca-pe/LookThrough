"""Signed live experiments and independently readable historical analyses."""
from decimal import Decimal, ROUND_HALF_UP
from collections import OrderedDict
from threading import Lock
from typing import NamedTuple
import json

from flask import Blueprint, Response, abort, current_app, flash, jsonify, redirect, render_template, request, stream_with_context, url_for
from itsdangerous import BadData, URLSafeSerializer
from werkzeug.datastructures import MultiDict

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import defer

from app.extensions import db
from app.models import MonteCarloSnapshot
from app.services.ledger_writes import ledger_write
from app.services.monte_carlo_archive import check_capacity, path_data, prepare_snapshot, read_analysis, sources
from app.retirement_forms import AnalysisForm, DeleteAnalysisForm, SaveAnalysisForm
from app.retirement import _basis_digest, _read_affordability_review, _review_flexible, _review_is_saved
from app.retirement_forms import MonteCarloForm, MonteCarloAllocationForm, RetirementAffordabilityForm
from app.services.retirement_affordability import prepare_affordability, solve_affordability
from app.services.retirement_plans import plan_incomes, adopted_plan
from app.services.retirement_resilience import POLICY_VERSION
from app.services.retirement_monte_carlo import (
    MODEL_VERSION, PATH_COUNT, ROLES, MonteCarloValidationError,
    comparison_steps, inspect_path, prepare_experiment, allocation_feedback,
)
from app.setup import _current_portfolio
from app.template_filters import money_amount

monte_carlo_blueprint = Blueprint('monte_carlo', __name__, url_prefix='/retirement/monte-carlo')


def _serializer():
    return URLSafeSerializer(current_app.secret_key, salt='retirement-monte-carlo')


def _allocation_feedback(fields):
    form = MonteCarloAllocationForm(fields, meta={'csrf': False})
    if not form.validate():
        return {'state': 'invalid', 'total': None, 'difference': None, 'errors': form.errors,
                'message': 'Enter a valid percentage from 0 to 100 in every role, using at most six decimal places, to calculate the total. Use 0 for no allocation.'}
    return allocation_feedback(form.percentages())


@monte_carlo_blueprint.post('/allocation-check')
def allocation_check():
    response = jsonify(_allocation_feedback(request.form))
    response.headers['Cache-Control'] = 'no-store'
    return response


class _ReviewedSources(NamedTuple):
    review: dict
    form: RetirementAffordabilityForm
    basis: dict
    summary: dict
    evidence: dict
    digest: str


def _review_sources(token, portfolio):
    # The save-time recheck needs only the signed basis and source evidence.
    review = _read_affordability_review(token, portfolio)
    form = RetirementAffordabilityForm(MultiDict(review['fields']), meta={'csrf': False})
    if not form.validate():
        abort(400)
    basis, summary = prepare_affordability(portfolio, form.values())
    if review.get('digest') != _basis_digest(basis):
        return None
    # Source metadata also matters for FD risk mapping and inspectable evidence.
    evidence = sources(summary)
    evidence['income_assumptions'] = [
        {key: getattr(row, key) for key in ('name','annual_amount','currency_code','start_date','end_date','inflation_decimal')}
        for row in plan_incomes(basis['plan']['id'])
    ]
    digest = _basis_digest({'basis': basis, 'sources': evidence})
    return _ReviewedSources(review, form, basis, summary, evidence, digest)


def _load_review(token, portfolio):
    inputs = _review_sources(token, portfolio)
    if inputs is None:
        return None
    review, form, basis, summary, evidence, digest = inputs
    solved = solve_affordability(basis)
    flexible = _review_flexible(review, basis, solved)
    if flexible is None:
        raise MonteCarloValidationError('Review a complete retirement projection with a chosen Flexible budget first.')
    return (basis, summary, solved['flexible_amount'], digest, evidence['income_assumptions'], flexible,
            _review_is_saved(form, flexible, adopted_plan(portfolio.id), portfolio))


def _chart(result):
    def display(value):
        return money_amount(value).replace(',', '')
    charts = []
    for allocation in result['allocations']:
        rows = allocation['rows']
        charts.append({'label': allocation['label'], 'ages': [r['ending_age'] for r in rows],
                       **{q: [display(r['real'][q]) for r in rows] for q in ('p10', 'median', 'p90')},
                       'readouts': [{basis: {q: 'USD ' + money_amount(row[basis][q]) for q in ('p10', 'median', 'p90')}
                                    for basis in ('real', 'nominal')} for row in rows]})
    values = [Decimal(value) for chart in charts for key in ('p10', 'p90') for value in chart[key]]
    values += [result['legacy_real'], Decimal('0')]
    return {'allocations': charts, 'goal': display(result['legacy_real']),
            'minimum': display(min(values)), 'maximum': display(max(values) if max(values) > min(values) else min(values) + 1)}


def _run(experiment, percentages):
    for update in _run_steps(experiment, percentages):
        if 'result' in update:
            return update['result']


def _run_steps(experiment, percentages):
    # Keep at most four runs with compressed histories so report/path
    # selection can reuse results without rerunning the full simulation.
    # Every route checks the reviewed source digest before consulting this cache.
    cache, lock = current_app.extensions.setdefault('monte_carlo_summaries', (OrderedDict(), Lock()))
    key = _basis_digest({'version': MODEL_VERSION, 'path_count': PATH_COUNT,
                         'basis': experiment['basis'], 'percentages': percentages,
                         'resilience': experiment['resilience'], 'policy_version': POLICY_VERSION})
    with lock:
        cached = cache.get(key)
        if cached is not None:
            cache.move_to_end(key)
    if cached is not None:
        yield {'result': cached}
        return
    for update in comparison_steps(experiment, percentages):
        if 'result' not in update:
            yield update
        else:
            result = update['result']
    with lock:
        cache[key] = result
        cache.move_to_end(key)
        while len(cache) > 4:
            cache.popitem(last=False)
    yield {'result': result}


def _stream_run(experiment, percentages, result_url):
    # The request itself runs the engine. No background worker or stored job.
    @stream_with_context
    def updates():
        try:
            for update in _run_steps(experiment, percentages):
                event = {'url': result_url} if 'result' in update else update
                yield json.dumps(event) + '\n'
        except (ArithmeticError, ValueError) as error:
            current_app.logger.error('Monte Carlo run failed: %s', type(error).__name__)
            yield json.dumps({'error': 'This comparison could not be calculated. No new results are available. Review the assumptions and try again.'}) + '\n'
    return Response(updates(), mimetype='application/x-ndjson', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})


def _workspace(report=False, saving=False):
    submitting = request.method == "POST" and not saving
    portfolio = _current_portfolio()
    if portfolio is None:
        return redirect(url_for('setup.show'))
    run_token = (request.form if saving else request.args).get('run', '')
    if saving and not run_token:
        abort(400)
    payload = None
    if run_token:
        try:
            payload = _serializer().loads(run_token)
        except BadData:
            abort(400, 'This comparison link is invalid. Run the comparison again.')
        if not isinstance(payload, dict) or payload.get('version') != MODEL_VERSION:
            abort(400, 'The comparison model changed. Run a new comparison.')
        if payload.get('path_count') != PATH_COUNT:
            abort(400, 'The comparison path count changed. Run a new comparison from Retirement.')
    if report and payload is None:
        abort(400, 'Open the report from a completed comparison.')
    review_token = request.form.get('review', '') if submitting else payload.get('review', '') if payload else request.args.get('review', '')
    base_context = dict(portfolio_name=portfolio.name, review_token=review_token, roles=ROLES, path_count=PATH_COUNT)
    try:
        loaded = _load_review(review_token, portfolio)
        if loaded is None:
            return render_template('retirement/changed.html', portfolio_name=portfolio.name), 409
        basis, summary, allowance, digest, income_assumptions, reviewed_flexible, review_is_saved = loaded
        experiment = prepare_experiment(basis, summary, reviewed_flexible)
    except MonteCarloValidationError as error:
        return render_template('retirement/monte_carlo_unavailable.html', error=str(error), **base_context), 422
    if payload and payload.get('source_digest') != digest:
        return render_template('retirement/changed.html', portfolio_name=portfolio.name), 409
    # Editable alternatives obey the input precision contract. Balance the
    # rounding residual in the largest role; keep current model weights exact.
    defaults = {role: value.quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)
                for role, value in experiment['current_percentages'].items()}
    largest = max(defaults, key=defaults.get)
    defaults[largest] += Decimal('100') - sum(defaults.values(), Decimal('0'))
    initial = {'review': review_token, 'source_digest': digest, 'flexible_amount': str(reviewed_flexible),
               **{role + '_percent': str(value) for role, value in defaults.items()}}
    if payload:
        if not isinstance(payload.get('fields'), dict):
            abort(400)
        if (payload['fields'].get('resilience', 'fixed') != 'fixed'
                and payload.get('policy_version') != POLICY_VERSION):
            abort(400, 'The spending rule changed. Run a fresh comparison.')
        # Signed comparisons predating the strategy selector used fixed spending.
        initial['resilience'] = 'fixed'
        initial.update(payload['fields'])
    # GET includes a fresh CSRF token for the next POST; signed GET inputs are
    # validated separately with CSRF disabled because GET performs no write.
    inputs = request.form.copy() if submitting else MultiDict(initial)
    if inputs.get('resilience') == 'core_only':
        # Core alone is the existing fixed policy with a zero discretionary target.
        inputs['flexible_amount'] = '0'
    form = MonteCarloForm(inputs)
    if submitting or payload:
        valid = form.validate() if submitting else MonteCarloForm(inputs, meta={'csrf': False}).validate()
        if form.source_digest.data != digest:
            return render_template('retirement/changed.html', portfolio_name=portfolio.name), 409
        if payload and not valid:
            abort(400, 'The comparison inputs are invalid. Run a new comparison.')
        if valid:
            experiment = prepare_experiment(basis, summary, form.flexible_amount.data,
                                            resilience='fixed' if form.resilience.data == 'core_only' else form.resilience.data)
        if valid and submitting:
            fields = {name: str(form[name].data) for name in ('flexible_amount', 'resilience', *(role + '_percent' for role in ROLES))}
            token = _serializer().dumps({'version': MODEL_VERSION, 'path_count': PATH_COUNT, 'review': review_token,
                                         'policy_version': POLICY_VERSION, 'source_digest': digest, 'fields': fields})
            result_url = url_for('monte_carlo.index', run=token)
            if request.headers.get('X-Monte-Carlo-Progress') == '1':
                return _stream_run(experiment, form.percentages(), result_url)
            return redirect(result_url)
    result = None
    paths = None
    path_number = 1
    path_error = None
    if payload:
        try:
            result = _run(experiment, form.percentages())
            if report:
                try:
                    path_number = int(request.args.get('path', '1'))
                    if not 1 <= path_number <= PATH_COUNT:
                        raise ValueError
                except ValueError:
                    path_error = f'Choose a whole path number from 1 to {PATH_COUNT}.'
                    path_number = 1
                if not path_error:
                    paths = inspect_path(experiment, form.percentages(), path_number)
        except (ArithmeticError, ValueError) as error:
            current_app.logger.error('Monte Carlo run failed: %s', type(error).__name__)
            return render_template('retirement/monte_carlo_unavailable.html',
                                   error='This comparison could not be calculated. No outcome frequencies are available. Review the assumptions and try again.', **base_context), 422
    if result and not report:
        context = dict(experiment=experiment, result=result, roles=ROLES,
                       income_assumptions=income_assumptions, summary=sources(summary),
                       reviewed_flexible=reviewed_flexible, allowance=allowance)
        if saving:
            # Freeze this exact run before acquiring the writer. A cache miss
            # can take minutes, and serializing histories can also be costly.
            item = prepare_snapshot(portfolio.id, context)
            with ledger_write(ValueError, 'slot'):
                current = _current_portfolio()
                if current is None or current.id != item.portfolio_id:
                    abort(409, 'The portfolio changed. Review the projection again.')
                fresh = _review_sources(review_token, current)
                if fresh is None or fresh.digest != digest:
                    return render_template('retirement/changed.html', portfolio_name=current.name), 409
                return _save_page(context, current, run_token, prepared=item)
        setup = dict(form=form, review_is_saved=review_is_saved,
                     allocation_feedback=_allocation_feedback(MultiDict(initial)))
        return _results(context, portfolio, run_token=run_token, review_token=review_token, setup=setup)
    return render_template('retirement/monte_carlo_details.html' if report else 'retirement/monte_carlo.html',
                           form=form, experiment=experiment, basis=basis, summary=summary,
                           allocation_feedback=_allocation_feedback(MultiDict({role + '_percent': form[role + '_percent']._value() for role in ROLES})),
                           allowance=allowance, result=result, chart=_chart(result) if result else None,
                           reviewed_flexible=reviewed_flexible, review_is_saved=review_is_saved,
                           income_assumptions=income_assumptions,
                           run_token=run_token, paths=paths, path_number=path_number, path_error=path_error,
                           **base_context), 422 if form.errors or path_error else 200


@monte_carlo_blueprint.route('', methods=['GET', 'POST'])
def index():
    return _workspace()


@monte_carlo_blueprint.get('/details')
def details():
    return _workspace(report=True)

VIEWS = {'overview': 'Overview', 'lifestyle': 'Lifestyle', 'capital': 'Capital',
         'risk': 'Risk', 'paths': 'Explore paths', 'assumptions': 'Assumptions'}


def _results(context, portfolio, *, item=None, run_token=None, review_token=None, setup=None):
    result = context['result']
    experiment = context['experiment']
    plan = experiment['basis']['plan']
    view = request.args.get('view', 'overview')
    if view == 'save' and not item:
        return _save_page(context, portfolio, run_token)
    if view not in VIEWS:
        abort(404)
    mix = request.args.get('mix', 0, type=int)
    if mix not in (0, 1):
        abort(400)
    strategies = result['analysis'][mix]
    strategy = request.args.get('strategy', 1 if result.get('resilience') else 0, type=int)
    if not 0 <= strategy < len(strategies):
        abort(400)
    money_basis = 'nominal' if request.args.get('money') == 'nominal' else 'real'
    number = request.args.get('path', 1, type=int)
    error = None
    path = None
    if view == 'paths':
        if not 1 <= number <= result['path_count'] or ('path' in request.args and
                request.args.get('path', type=int) is None):
            error = f"Choose a whole path number from 1 to {result['path_count']}."
        else:
            block = item.paths_text.split('\n')[number-1] if item else result['histories'][number-1]
            returns, mixes = path_data(context, block)
            path = dict(returns=returns, histories=mixes[mix])
    args = dict(run=run_token) if not item else dict(key=item.id)
    endpoint = 'monte_carlo.saved' if item else 'monte_carlo.index'
    def link(section, **changes):
        options = dict(view=section, mix=mix, strategy=strategy, money=money_basis)
        if section == 'paths' and not error:
            options['path'] = number
        options.update(changes)
        return url_for(endpoint, **args, **options)
    return render_template('retirement/analysis.html', **context, portfolio_name=portfolio.name,
                           item=item, view=view, views=VIEWS, link=link, mix=mix, strategy=strategy,
                           stats=strategies[strategy], strategies=strategies, money_basis=money_basis,
                           run_token=run_token, review_token=review_token, setup=setup,
                           path=path, path_number=number, path_error=error, basis=experiment['basis'], p=plan,
                           chart=_chart(result) if view == 'overview' else None), 422 if error else 200


def _slots(portfolio, *, include_payload=True):
    query = select(MonteCarloSnapshot).filter_by(portfolio_id=portfolio.id)
    if not include_payload:
        query = query.options(defer(MonteCarloSnapshot.payload_json))
    return {row.slot: row for row in db.session.scalars(query)}


def _save_page(context, portfolio, token, *, prepared=None):
    saving = prepared is not None
    slots = _slots(portfolio, include_payload=False)
    free = next((i for i in range(1, 11) if i not in slots), None)
    slot = request.args.get('slot', free or 1, type=int)
    form = SaveAnalysisForm()
    if not saving:
        if not 1 <= slot <= 10:
            abort(400)
        form.slot.data = slot
        form.previous.data = slots[slot].id if slot in slots else ''
        form.name.data = f"Retirement at {context['experiment']['basis']['plan']['withdrawal_start_age_years']} · {context['experiment']['basis']['as_of_date']}"
    elif 'slot' not in request.form:
        form.slot.data = free
    slot = form.slot.data
    current = slots.get(slot)
    if saving:
        valid = form.validate()
        if not 1 <= (slot or 0) <= 10:
            form.slot.errors = ['Select one of the ten slots.']
        elif form.previous.data and (not current or form.previous.data != current.id):
            abort(409, 'This slot changed since you opened this page. Choose a slot again.')
        elif current and (not form.replace.data or form.previous.data != current.id):
            form.replace.errors = ['Review and confirm the replacement before saving.']
            form.previous.data = current.id
        elif valid:
            if current:
                db.session.delete(current)
                db.session.flush()
            check_capacity(prepared)
            prepared.slot = slot
            prepared.name = form.name.data
            prepared.notes = form.notes.data
            db.session.add(prepared)
            db.session.commit()
            flash(f'Analysis saved in slot {slot}.', 'success')
            return redirect(url_for('monte_carlo.saved', key=prepared.id))
    return render_template('retirement/analysis_library.html', form=form, slots=slots, slot=slot,
                           current=current, run_token=token, context=context,
                           portfolio_name=portfolio.name), 422 if saving else 200


@monte_carlo_blueprint.get('/saved')
def library():
    portfolio = _current_portfolio()
    if not portfolio:
        return redirect(url_for('setup.show'))
    slots = _slots(portfolio)
    summaries = {slot: read_analysis(row.payload_json, row.as_of_date) for slot, row in slots.items()}
    by_id = {slots[i].id: slots[i] for i in sorted(slots)}
    choices = list(by_id)[:2]
    compared = None
    error = None
    if 'first' in request.args or 'second' in request.args:
        choices = [request.args.get(key) for key in ('first', 'second')]
        if any(key not in by_id for key in choices):
            flash('A selected snapshot is no longer available. Choose again.', 'error')
            return redirect(url_for('monte_carlo.library'))
        if choices[0] == choices[1]:
            error = 'Select two different saved analyses.'
        else:
            compared = [by_id[key] for key in choices]
    return render_template('retirement/analysis_library.html', portfolio_name=portfolio.name,
                           slots=slots, summaries=summaries, choices=choices,
                           compared=compared, compare_error=error), 422 if error else 200


@monte_carlo_blueprint.post('/saved')
def save():
    try:
        return _workspace(saving=True)
    except (SQLAlchemyError, ValueError) as exc:
        db.session.rollback()
        abort(409, str(exc.args[-1]) if isinstance(exc, ValueError) else
              'Could not save this analysis. The previous slot was preserved. Please try again.')


def _item(key):
    portfolio = _current_portfolio()
    if not portfolio:
        abort(404)
    item = db.session.scalar(select(MonteCarloSnapshot).filter_by(id=key, portfolio_id=portfolio.id))
    if not item:
        abort(404)
    return portfolio, item


@monte_carlo_blueprint.get('/saved/<key>')
def saved(key):
    portfolio, item = _item(key)
    data = read_analysis(item.payload_json, item.as_of_date)
    return _results(data, portfolio, item=item)


@monte_carlo_blueprint.route('/saved/<key>/edit', methods=['GET', 'POST'])
@monte_carlo_blueprint.route('/saved/<key>/delete', methods=['POST'], endpoint='delete')
def edit(key):
    portfolio, item = _item(key)
    deleting = request.endpoint == 'monte_carlo.delete'
    form = AnalysisForm(obj=item, formdata=request.form if not deleting and request.method == 'POST' else None)
    delete_form = DeleteAnalysisForm()
    if request.method == 'POST' and (delete_form if deleting else form).validate():
        try:
            if deleting:
                db.session.delete(item)
            else:
                item.name, item.notes = form.name.data, form.notes.data
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            abort(409, 'Could not update this slot. Reload the saved analyses and try again.')
        return redirect(url_for('monte_carlo.library') if deleting else url_for('monte_carlo.saved', key=key))
    return render_template('retirement/analysis_edit.html', portfolio_name=portfolio.name, item=item,
                           form=form, delete_form=delete_form), 422 if request.method == 'POST' else 200
