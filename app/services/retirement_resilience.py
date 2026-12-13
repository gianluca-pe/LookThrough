"""Paired spending experiments. Each annual decision sees only opening resources."""

from decimal import Decimal
from statistics import median

from app.services.retirement import _apply_returns, _pool_total, _rebalance, run_generated_projection


ZERO = Decimal(0)
LEVELS = (100, 75, 50, 25, 0)
STRATEGIES = ('Fixed', 'Adaptive', 'Core only')
PRIORITIES = {'core': 'Protect Core', 'legacy': 'Protect Core and the final-age goal'}
POLICY_VERSION = 'quarters-v1'


class SpendingSchedule:
    """Precompute each level's required opening capital for one target mix."""

    def __init__(self, basis, weights, priority):
        if priority not in PRIORITIES:
            raise ValueError('Choose a resilience priority.')
        self.weights = weights
        self.growth = basis['role_returns']
        self.reserve = basis['legacy_target_reporting_amount'] if priority == 'legacy' else ZERO
        inputs = basis['_inputs']
        plan = inputs['plan']
        self.ages = range(plan.withdrawal_start_age_years, plan.final_age_years)
        self.budgets = {}
        self.needs = {}
        self.required = {}
        # Spending precedes returns. With unrestricted capital, discount the
        # next opening requirement by one year of rebalanced portfolio growth.
        factor = sum(weights[k] * (1 + self.growth[k]) for k in weights)
        for age in reversed(self.ages):
            tiers = inputs['annual_tiers'][age - plan.current_age_years]
            income = sum((r['amount'] for r in inputs['income_schedule'].get(str(age), ())), ZERO)
            core = tiers['core'] * basis['spending']['fx_rate']
            target = tiers['flexible'] * basis['spending']['fx_rate']
            for level in LEVELS:
                budget = target if level == 100 else target * (Decimal(level) / 100)
                self.budgets[age, level] = budget
                net = core + budget - income
                self.needs[age, level] = net
                # A surplus today can settle residual opening debt. A future
                # surplus cannot finance an earlier payment.
                later = max(ZERO, self.required.get((age + 1, level), self.reserve))
                self.required[age, level] = net + later / factor

    def _fits_with_locks(self, age, level, liquid, locked):
        # Forecast locked sources only until the final unlock. Pooling liquid
        # capital here preserves its common rebalanced mix. Actual withdrawals
        # in the annual engine retain individual source identities.
        frozen = [{**p, 'roles': p['roles'].copy()} for p in locked]
        for year in range(age, self.ages.stop):
            liquid += sum((_pool_total(p) for p in frozen if p['available_from_age'] == year), ZERO)
            frozen = [p for p in frozen if p['available_from_age'] > year]
            if not frozen:
                return liquid >= self.required[year, level]
            liquid -= self.needs[year, level]
            if liquid < 0:
                return False
            tradable = {'roles': {'liquidity': liquid}, 'available_from_age': year}
            forecast = [tradable, *frozen]
            _rebalance(forecast, year, self.weights, evidence=False)
            _apply_returns(forecast, self.growth)
            liquid = _pool_total(tradable)
        return liquid + sum((_pool_total(p) for p in frozen), ZERO) >= self.reserve

    def supported(self, age, pools, debt):
        liquid = -debt
        locked = []
        for pool in pools:
            if pool['available_from_age'] > age:
                if _pool_total(pool) > 0:
                    locked.append(pool)
            else:
                liquid += _pool_total(pool)
        for level in LEVELS:
            if locked:
                fits = self._fits_with_locks(age, level, liquid, locked)
            else:
                fits = liquid >= self.required[age, level]
            if fits:
                return level
        return 0

    def adaptive_rule(self):
        # Each path starts at the full target with no prior recovery credit.
        level = 100
        recovery = False

        def review(age, pools, debt):
            nonlocal level, recovery
            supported = self.supported(age, pools, debt)
            if supported < level:
                level = supported
                recovery = False
            elif supported > level and recovery:
                level += 25
                recovery = False
            else:
                recovery = supported > level
            return {'level': level, 'supported': supported, 'budget': self.budgets[age, level]}

        return review


def _core_only(age, pools, debt):
    return {'level': 0, 'budget': ZERO}


def _frequency(count, total):
    return {'count': count, 'share': Decimal(count) / total} if total else None


class Resilience:
    """Collect aggregate outcomes for one mix without caching individual paths."""

    def __init__(self, experiment, weights):
        self.basis = experiment['basis']
        self.schedule = SpendingSchedule(self.basis, weights, experiment['resilience'])
        self.target = self.basis['_inputs']['plan'].flexible_amount
        self.count = 0
        self.core = [0, 0, 0]
        self.full = [0, 0, 0]
        self.goal = [0, 0, 0]
        self.paid = [ZERO, ZERO, ZERO]
        self.rescued = self.restored = self.halved = self.suspended = 0
        self.streaks = []
        self.annual = {age: dict.fromkeys(LEVELS, 0) for age in self.schedule.ages}

    def _runs(self, returns, fixed):
        if not self.target:
            return fixed, fixed, fixed
        adaptive, essential = (
            run_generated_projection(self.basis, returns, self.schedule.weights,
                                     compact=True, spending_rule=rule)
            for rule in (self.schedule.adaptive_rule(), _core_only)
        )
        return fixed, adaptive, essential

    def _payments(self, age, fixed, adaptive):
        target = self.schedule.budgets[age, 100]
        decision = adaptive.get('decision') or {'level': 100, 'supported': 100, 'budget': ZERO}
        return {
            'age': age, **decision, 'target': target,
            'fixed_paid': target - fixed['flexible_resource_shortfall_amount'],
            'paid': decision['budget'] - adaptive['flexible_resource_shortfall_amount'],
        }

    def inspect(self, returns, fixed):
        _, adaptive, essential = self._runs(returns, fixed)
        rows = []
        for age in self.schedule.ages:
            index = age - self.basis['assumption'].current_age_years
            adjusted = adaptive['years'][index]
            core = essential['years'][index]
            rows.append({
                **self._payments(age, fixed['years'][index], adjusted),
                'adaptive_gap': adjusted['core_shortfall_amount'],
                'core_only_gap': core['core_shortfall_amount'],
                'adaptive_end': adjusted['ending_value_amount'],
                'core_only_end': core['ending_value_amount'],
            })
        return rows

    def record(self, returns, fixed, fixed_funded):
        runs = self._runs(returns, fixed)
        self.count += 1
        successes = []
        for i, run in enumerate(runs):
            success = all(y['core_shortfall_amount'] == 0 for y in run['years'])
            successes.append(success)
            self.core[i] += success
            self.goal[i] += run['final_value_amount'] >= self.basis['legacy_target_reporting_amount']
        self.rescued += successes[1] and not successes[0]
        streak = longest = 0
        minimum = 100
        restored = False
        for age in self.schedule.ages:
            index = age - self.basis['assumption'].current_age_years
            row = self._payments(age, fixed['years'][index], runs[1]['years'][index])
            level = row['level']
            self.annual[age][level] += 1
            if self.target:
                self.paid[0] += row['fixed_paid'] / row['target']
                self.paid[1] += row['paid'] / row['target']
            minimum = min(minimum, level)
            if level < 100:
                streak += 1
                longest = max(longest, streak)
            else:
                restored |= streak > 0
                streak = 0
        if longest:
            self.streaks.append(longest)
            self.halved += minimum <= 50
            self.suspended += minimum == 0
            self.restored += restored
        # A voluntary cut counts against the original lifestyle even when
        # every payment under the adjusted budget was affordable.
        self.full[0] += fixed_funded
        self.full[1] += not longest and fixed_funded
        self.full[2] += not self.target and fixed_funded
        return runs

    def summary(self):
        cut = len(self.streaks)
        years = len(self.schedule.ages)
        strategies = []
        for i, label in enumerate(STRATEGIES):
            share = self.paid[i] / (self.count * years) if self.target else None
            strategies.append({
                'label': label, 'core': _frequency(self.core[i], self.count),
                'full': _frequency(self.full[i], self.count),
                'goal': _frequency(self.goal[i], self.count),
                'flexible_share': share,
                'annual_paid': self.target * share if share is not None else ZERO,
            })
        return {
            'strategies': strategies,
            'rescued': self.rescued, 'fixed_gaps': self.count - self.core[0],
            'cut': _frequency(cut, self.count), 'never_cut': _frequency(self.count - cut, self.count),
            'halved': _frequency(self.halved, self.count),
            'suspended': _frequency(self.suspended, self.count),
            'restored': _frequency(self.restored, cut),
            'median_streak': median(map(Decimal, self.streaks)) if cut else None,
            'annual': self.annual,
        }
