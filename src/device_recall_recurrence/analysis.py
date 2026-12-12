"""Estimate how often, how soon and for which causes device recalls recur."""
from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.duration.hazard_regression import PHReg

from .survival import at, clustered_ci, km_curve

START = "2005-01-01"  # only recalls closed from here on enter the cohort
YEAR = 365
MIN_GROUP = 200       # smaller groups are not reported
REFERENCE_CAUSE = "Proceso de fabricación"
BANDS = ("1", "2", "3-4", "5+")


def days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def band(link_no: int) -> str:
    return "1" if link_no == 1 else "2" if link_no == 2 else "3-4" if link_no <= 4 else "5+"


def observations(rows, cutoff: str, origin: str = "closed", following: str = "next_after_close"):
    """Return (manufacturer, days observed, recurred) for each recall in the cohort."""
    return [
        (r["fei"], days(r[origin], r[following] or cutoff), r[following] is not None)
        for r in rows
        if r[origin] and START <= r[origin] < cutoff
    ]


def summary(obs) -> dict:
    curve = km_curve(obs)
    low, high = clustered_ci(obs, 5 * YEAR)
    return {"recalls": len(obs), "manufacturers": len({o[0] for o in obs}),
            "recurred": sum(o[2] for o in obs), "y1": at(curve, YEAR), "y3": at(curve, 3 * YEAR),
            "y5": at(curve, 5 * YEAR), "y5_low": low, "y5_high": high}


def by_group(rows, cutoff: str, key) -> dict[str, dict]:
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    found = {k: observations(g, cutoff) for k, g in groups.items()}
    return {k: summary(obs) for k, obs in sorted(found.items()) if len(obs) >= MIN_GROUP}


def model_frame(rows, cutoff: str) -> pd.DataFrame:
    cohort = [r for r in rows if r["closed"] and START <= r["closed"] < cutoff]
    frame = pd.DataFrame({
        "fei": [r["fei"] for r in cohort],
        "days": [days(r["closed"], r["next_after_close"] or cutoff) for r in cohort],
        "event": [int(r["next_after_close"] is not None) for r in cohort],
        "cause": [r["cause_group"] for r in cohort],
        "stratum": [f"{r['specialty']}|{band(r['link_no'])}" for r in cohort],
        "years": [int(r["closed"][:4]) - 2015 for r in cohort],
    })
    return frame


def recurrent_event_model(frame: pd.DataFrame) -> dict[str, dict]:
    """Gap-time Cox model stratified by specialty and recall order.

    Standard errors are clustered by manufacturer, since one firm contributes many recalls.
    """
    # Recalls censored before the first recurrence in their stratum never enter a risk set:
    # they add nothing to the likelihood but yield undefined score residuals in statsmodels.
    first_event = frame["stratum"].map(frame[frame["event"] == 1].groupby("stratum")["days"].min())
    frame = frame[frame["days"] >= first_event]
    causes = sorted(set(frame["cause"]) - {REFERENCE_CAUSE})
    design = np.column_stack([(frame["cause"] == c).astype(float) for c in causes] + [frame["years"]])
    model = PHReg(frame["days"].to_numpy(float), design, status=frame["event"].to_numpy(),
                  strata=frame["stratum"].to_numpy(), ties="efron")
    fit = model.fit(groups=pd.factorize(frame["fei"])[0])
    ci = np.exp(fit.conf_int())
    if not np.isfinite(ci).all():
        raise ArithmeticError("clustered confidence intervals are undefined")
    return {name: {"hr": float(np.exp(fit.params[i])), "low": float(ci[i, 0]), "high": float(ci[i, 1])}
            for i, name in enumerate([*causes, "year"])}


def run(db: Path, sql_dir: Path) -> dict:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    con.executescript((sql_dir / "01_recall_chains.sql").read_text(encoding="utf-8"))
    rows = con.execute("SELECT * FROM recurrence ORDER BY fei, product_code, link_no").fetchall()
    cutoff = con.execute("SELECT MAX(event_date_initiated) FROM raw_recall").fetchone()[0]
    records, events = con.execute(
        "SELECT COUNT(*), COUNT(DISTINCT res_event_number) FROM raw_recall").fetchone()
    open_by_year = [dict(r) for r in con.execute((sql_dir / "02_data_quality.sql").read_text(encoding="utf-8"))]
    con.close()

    cohort = [r for r in rows if r["closed"] and START <= r["closed"] < cutoff]
    open_days = sorted(days(r["initiated"], r["closed"]) for r in cohort)
    overlap = sum(1 for r in cohort if r["next_after_start"] and r["next_after_start"] <= r["closed"])
    software = [r for r in rows if r["cause_group"] == "Software"]
    curves = {b: km_curve(observations([r for r in rows if band(r["link_no"]) == b], cutoff)) for b in BANDS}
    return {
        "cutoff": cutoff,
        "coverage": {"records": records, "events": events, "links": len(rows),
                     "chains": len({(r["fei"], r["product_code"]) for r in rows}), "cohort": len(cohort)},
        "overall": summary(observations(rows, cutoff)),
        "median_days_open": open_days[len(open_days) // 2],
        "overlap_share": overlap / len(cohort),
        "sensitivity": {
            "same_cause": summary(observations(rows, cutoff, following="next_same_cause")),
            "from_initiation": summary(observations(rows, cutoff, "initiated", "next_after_start")),
            "initiated_before_2020": summary(
                observations([r for r in rows if r["initiated"] < "2020-01-01"], cutoff)),
            "software_outside_radiology": summary(
                observations([r for r in software if r["specialty"] != "Radiology"], cutoff)),
        },
        "software_radiology_share": len(observations(
            [r for r in software if r["specialty"] == "Radiology"], cutoff)) / len(observations(software, cutoff)),
        "by_order": by_group(rows, cutoff, lambda r: band(r["link_no"])),
        "by_cause": by_group(rows, cutoff, lambda r: r["cause_group"]),
        "by_specialty": by_group(rows, cutoff, lambda r: r["specialty"]),
        "curves": {b: [at(c, round(m * YEAR / 12)) for m in range(0, 61, 3)] for b, c in curves.items()},
        "model": recurrent_event_model(model_frame(rows, cutoff)),
        "open_by_year": open_by_year,
    }


def rounded(value):
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return value


def write_json(results: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rounded(results), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
