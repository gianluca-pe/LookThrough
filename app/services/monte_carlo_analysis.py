"""Collect distributions and compact paired histories during the original run."""

from base64 import b64decode, b64encode
from decimal import Decimal
from itertools import accumulate
import json
from statistics import median
import zlib

ZERO = Decimal(0)
QUANTILES = dict(p10=Decimal('.1'), p25=Decimal('.25'), median=Decimal('.5'),
                 p75=Decimal('.75'), p90=Decimal('.9'))


def percentile(sorted_values, fraction):
    position = Decimal(len(sorted_values) - 1) * fraction
    lower = int(position)
    remainder = position - lower
    return sorted_values[lower] if remainder == 0 else sorted_values[lower] + remainder * (sorted_values[lower+1] - sorted_values[lower])


def histogram(values):
    """Equal-width bins. Use upper edges for assignment so labels and counts agree."""
    low, high = min(values), max(values)
    size = 10 if high > low else 1
    edges = [low + (high - low) * i / size for i in range(size)] + [high]
    counts = [0] * size
    for value in values:
        index = 0
        while index < size - 1 and value >= edges[index + 1]:
            index += 1
        counts[index] += 1
    return dict(lower=edges[:-1], upper=edges[1:], counts=counts)


def typical(values):
    return median(map(Decimal, values)) if values else None


class Distribution:
    def __init__(self, basis, label):
        plan = basis['_inputs']['plan']
        self.label = label
        self.start = plan.current_age_years
        self.retire = plan.withdrawal_start_age_years
        self.end = plan.final_age_years
        self.target = plan.flexible_amount
        self.goal = basis['legacy_target_reporting_amount']
        self.factors = [(1 + plan.core_inflation_decimal) ** i for i in range(self.end - self.start + 1)]
        self.samples = [[] for _ in range(self.end - self.start)]
        self.first = [0] * (self.end - self.retire)
        self.gaps, self.durations, self.cuts, self.recoveries = [], [], [], []
        self.locked = self.at_goal = self.full = self.suspended = self.relapses = 0
        self.paid = ZERO
        self.examples = {}

    def record(self, projection, number):
        gap = ZERO
        years = 0
        cut = None
        recovered = False
        relapse = False
        history = []
        for i, row in enumerate(projection['years']):
            age = self.start + i
            balance = row['ending_value_amount']
            self.samples[i].append(balance)
            shortage = row['core_shortfall_amount']
            paid = row['flexible_paid_amount']
            level = supported = None
            if age >= self.retire:
                self.paid += paid / self.factors[i]
                if shortage:
                    if not years:
                        self.first[age - self.retire] += 1
                        # At a proportional shortfall all tradable assets have been spent.
                        self.locked += row['pre_return_assets'] > 0
                    gap += shortage / self.factors[i]
                    years += 1
                if self.target and self.label != 'Core only':
                    decision = row.get('decision') or {}
                    level = decision.get('level', 100)
                    supported = decision.get('supported')
                    self.full += level == 100
                    self.suspended += level == 0
                    if level < 100:
                        if cut is None:
                            cut = age
                            self.cuts.append(age)
                        relapse |= recovered
                    elif cut is not None and not recovered:
                        recovered = True
                        self.recoveries.append(age - cut)
            history.append([balance, shortage, paid, level, supported, row['core_paid_amount'],
                            row['flexible_target_amount']])
        self.at_goal += balance >= self.goal
        if years:
            self.gaps.append(gap)
            self.durations.append(years)
            self.examples.setdefault('Core shortfall', number)
        if recovered:
            self.examples.setdefault('Cut followed by recovery', number)
        if relapse:
            self.relapses += 1
        if not years and cut is not None:
            self.examples.setdefault('Core protected with cuts', number)
        return history

    def summary(self):
        capital = []
        for i, values in enumerate(self.samples, 1):
            values.sort()
            nominal = {key: percentile(values, fraction) for key, fraction in QUANTILES.items()}
            capital.append(dict(ending_age=self.start + i, nominal=nominal,
                                real={key: value / self.factors[i] for key, value in nominal.items()}))
        count = len(self.samples[-1])
        lifetime = self.paid / count
        desired = self.target * (self.end - self.retire)
        return dict(label=self.label, capital=capital, first=self.first, cumulative=list(accumulate(self.first)),
                    covered=count - len(self.gaps), core_share=Decimal(count - len(self.gaps)) / count,
                    goal_share=Decimal(self.at_goal) / count, locked_first=self.locked,
                    median_gap=typical(self.gaps), median_years=typical(self.durations),
                    severity=histogram(self.gaps) if self.gaps else None,
                    histogram=histogram(self.samples[-1]),
                    real_histogram=histogram([x / self.factors[-1] for x in self.samples[-1]]),
                    years_full=Decimal(self.full) / count, years_suspended=Decimal(self.suspended) / count,
                    first_cut=typical(self.cuts), recovery=typical(self.recoveries), relapses=self.relapses,
                    lifetime_paid=lifetime, desired=desired, forgone=desired - lifetime,
                    annual_paid=lifetime / (self.end - self.retire),
                    share=lifetime / desired if desired else None, examples=self.examples)


def pack_path(returns, mixes):
    # One bounded, independently readable block per path, Decimal strings throughout.
    data = json.dumps([returns, mixes], default=str, separators=(',', ':')).encode()
    return b64encode(zlib.compress(data, 3)).decode('ascii')


def unpack_path(block, horizon, strategies):
    reader = zlib.decompressobj()
    raw = reader.decompress(b64decode(block, validate=True), 1024 * 1024)
    if not reader.eof or reader.unused_data:
        raise ValueError('Invalid path data.')
    returns, mixes = json.loads(raw)
    if len(returns) != horizon or len(mixes) != 2:
        raise ValueError('Incomplete market path.')
    for row in returns:
        if set(row) != {'equity', 'income', 'liquidity', 'alternatives'}:
            raise ValueError('Incomplete returns.')
        for key in row:
            row[key] = exact(row[key])
    for mix in mixes:
        if len(mix) != strategies:
            raise ValueError('Incomplete strategies.')
        for rows in mix:
            if len(rows) != horizon:
                raise ValueError('Incomplete annual history.')
            for row in rows:
                if len(row) != 7 or any(v not in (None, 0, 25, 50, 75, 100) for v in row[3:5]):
                    raise ValueError('Invalid annual observation.')
                for i in (0, 1, 2, 5, 6):
                    row[i] = exact(row[i])
    return returns, mixes


def exact(value):
    if not isinstance(value, str) or len(value) > 200:
        raise ValueError('Invalid amount.')
    number = Decimal(value)
    if not number.is_finite() or abs(number.adjusted()) > 1000:
        raise ValueError('Invalid amount.')
    return number
