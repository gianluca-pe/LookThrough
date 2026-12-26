"""Versioned point-in-time evidence, independent of today's portfolio and model."""
from hashlib import sha256
import re
import zlib

from sqlalchemy import func, select

from app.extensions import db
from app.models import MonteCarloSnapshot
from app.services.monte_carlo_analysis import unpack_path
from app.services.retirement_scenarios import encode_payload, decode_payload

FORMAT = 1
SOURCE_FIELDS = (
    'registration_id', 'instrument_id', 'instrument_name', 'account_id', 'account_name',
    'institution_name', 'source_mode', 'native_amount', 'native_currency', 'value_date',
    'fx_date', 'fx_rate', 'fx_path', 'status', 'fixed_deposit', 'checkpoint_date',
    'latest_cash_effect_date', 'classification_date', 'access_note', 'portfolio_share_decimal',
    'present_access_decimal', 'earliest_access_date', 'role_weights', 'fire_bucket_code',
    'quantity', 'tracking_mode', 'reporting_amount', 'reporting_currency', 'missing_reason',
    'missing_source', 'stale_sources', 'included_reporting_amount', 'classification_source_note', 'cash_status',
)


def sources(summary):
    return {kind: [{key: row.get(key) for key in SOURCE_FIELDS} for row in summary[kind]]
            for kind in ('holdings', 'cash_balances')}


def checksum(payload, paths):
    return sha256((payload + '\n' + paths).encode()).hexdigest()


def prepare_snapshot(portfolio_id, context):
    """Build a transient archive without reserving a slot or writing to the database."""
    result = dict(context['result'])
    paths = '\n'.join(result.pop('histories'))
    payload = encode_payload(dict(context, result=result, version=FORMAT))
    return MonteCarloSnapshot(portfolio_id=portfolio_id, as_of_date=context['experiment']['basis']['as_of_date'],
                              payload_json=payload, paths_text=paths, checksum=checksum(payload, paths))


def check_capacity(item):
    """Run under the writer reservation after flushing any replaced row."""
    # Reserve room for other source tables and JSON encoding in a logical backup.
    size = func.length(MonteCarloSnapshot.paths_text) + func.length(MonteCarloSnapshot.payload_json)
    used = db.session.scalar(select(func.sum(size))) or 0
    if used + len(item.paths_text) + len(item.payload_json) > 192 * 1024 * 1024:
        raise ValueError('The saved analysis library is full. Back up your data and remove older analyses before saving.')


def read_analysis(payload, as_of):
    data = decode_payload(payload)
    result = data['result']
    plan = data['experiment']['basis']['plan']
    if (data['version'] != FORMAT or plan['base_date'] != as_of
            or len(result['analysis']) != 2 or len(result['allocations']) != 2
            or not 0 < result['path_count'] <= 1000):
        raise ValueError('Invalid analysis.')
    # JSON object keys are strings, including the annual policy levels.
    if 'resilience' in result:
        for mix in result['resilience']['mixes']:
            mix['annual'] = {int(age): {int(k): v for k, v in counts.items()}
                             for age, counts in mix['annual'].items()}
    return data


def path_data(context, block):
    plan = context['experiment']['basis']['plan']
    return unpack_path(block, plan['final_age_years'] - plan['current_age_years'],
                       3 if 'resilience' in context['result'] else 1)


def validate_archive(row):
    try:
        if (not re.fullmatch('[a-f0-9]{32}', row['id']) or not row['name'].strip()
                or len(row['name']) > 160 or len(row['notes']) > 2000
                or row['checksum'] != checksum(row['payload_json'], row['paths_text'])):
            raise ValueError
        data = read_analysis(row['payload_json'], row['as_of_date'])
        if data['experiment']['basis']['_inputs']['plan'].portfolio_id != row['portfolio_id']:
            raise ValueError
        blocks = row['paths_text'].split('\n')
        if len(blocks) != data['result']['path_count']:
            raise ValueError
        for block in blocks:
            path_data(data, block)
    except (ValueError, TypeError, KeyError, ArithmeticError, IndexError, AttributeError,
            RecursionError, zlib.error) as error:
        raise ValueError('Invalid or incomplete saved Monte Carlo analysis.') from error
