"""Kaplan-Meier cumulative incidence with manufacturer-clustered bootstrap intervals."""
from __future__ import annotations

import random
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence

Obs = tuple[str, int, bool]  # (cluster, days, recurred)


def km_curve(obs: Iterable[Obs]) -> tuple[list[int], list[float]]:
    """Return event days and cumulative probability of recurrence at each."""
    events, exits = Counter(), Counter()
    for _, days, hit in obs:
        exits[days] += 1
        events[days] += hit
    at_risk, surv = sum(exits.values()), 1.0
    days_out, prob = [0], [0.0]
    for day in sorted(exits):
        if events[day]:
            surv *= 1 - events[day] / at_risk
            days_out.append(day)
            prob.append(1 - surv)
        at_risk -= exits[day]
    return days_out, prob


def at(curve: tuple[list[int], list[float]], day: int) -> float:
    return curve[1][bisect_right(curve[0], day) - 1]


def clustered_ci(obs: Sequence[Obs], day: int, reps: int = 400, seed: int = 20261211) -> tuple[float, float]:
    """95% percentile interval, resampling manufacturers rather than recalls."""
    groups = defaultdict(list)
    for o in obs:
        groups[o[0]].append(o)
    pool, rng = list(groups.values()), random.Random(seed)  # noqa: S311 - statistics, not security
    stats = sorted(
        at(km_curve([o for g in rng.choices(pool, k=len(pool)) for o in g]), day) for _ in range(reps)
    )
    return stats[int(0.025 * reps)], stats[int(0.975 * reps) - 1]
