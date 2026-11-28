#!/usr/bin/env python3
"""
Validate GreenGauge's site-level checks on REAL industrial meter data.

Dataset: "Steel Industry Energy Consumption", UCI Machine Learning Repository,
V E Sathishkumar, Changsun Shin, Yongyun Cho (2021), DOI 10.24432/C52G8C, CC BY 4.0.
One year (2018) of 15-minute main-meter readings from DAEWOO Steel Co. Ltd,
Gwangyang, South Korea. Download Steel_industry_data.csv from
https://archive.ics.uci.edu/dataset/851

The data has no production counts and no machine-level meters, so this runs the
checks that need only a main meter:
  1. power factor and capacitor switching (APFC check)
  2. maximum demand
  3. time-of-day exposure
  4. anomaly detection against a baseline
  5. carbon
Rupee figures apply the Tamil Nadu HT I-A tariff in config/analytics.yaml:
"what this plant's meter readings would cost under a Tamil Nadu tariff".

  python tools/validate_real_data.py path/to/Steel_industry_data.csv --out validation
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
INTERVAL_H = 0.25                       # 15-minute data
LOW_LOAD_KW = 50                        # "machines stopped" for this plant (production runs at ~150-230 kW)

# Public holidays in South Korea in 2018, used only to label the days the detector flags.
KOREA_2018_HOLIDAYS = {
    "2018-01-01": "New Year's Day", "2018-02-15": "Lunar New Year", "2018-02-16": "Lunar New Year",
    "2018-02-17": "Lunar New Year", "2018-03-01": "Independence Movement Day", "2018-05-01": "Labour Day",
    "2018-05-05": "Children's Day", "2018-05-07": "Children's Day (substitute)", "2018-05-22": "Buddha's Birthday",
    "2018-06-06": "Memorial Day", "2018-06-13": "Local elections", "2018-08-15": "Liberation Day",
    "2018-09-23": "Chuseok", "2018-09-24": "Chuseok", "2018-09-25": "Chuseok", "2018-09-26": "Chuseok (substitute)",
    "2018-10-03": "National Foundation Day", "2018-10-09": "Hangul Day", "2018-12-25": "Christmas",
}


def load(path: str) -> pd.DataFrame:
    d = pd.read_csv(path, encoding="utf-8-sig")
    d = d.rename(columns={"Usage_kWh": "kwh", "Lagging_Current_Reactive.Power_kVarh": "kvarh_lag",
                          "Leading_Current_Reactive_Power_kVarh": "kvarh_lead", "CO2(tCO2)": "co2_t"})
    # Timestamps mark the END of each interval; midnight rows carry the previous day's date.
    stamp = pd.to_datetime(d["date"], format="%d/%m/%Y %H:%M")
    end = stamp.where(~((stamp.dt.hour == 0) & (stamp.dt.minute == 0)), stamp + pd.Timedelta(days=1))
    d["start"] = end - pd.Timedelta(minutes=15)
    d = d.sort_values("start").reset_index(drop=True)
    expected = pd.date_range(d["start"].iloc[0], periods=len(d), freq="15min")
    d.attrs["gaps"] = int((d["start"] != expected).sum())
    d["kw"] = d["kwh"] / INTERVAL_H
    d["kvar_lag"] = d["kvarh_lag"] / INTERVAL_H
    d["kvar_lead"] = d["kvarh_lead"] / INTERVAL_H
    d["date_only"] = d["start"].dt.date
    d["hour"] = d["start"].dt.hour + d["start"].dt.minute / 60
    d["month"] = d["start"].dt.month
    d["dow"] = d["start"].dt.dayofweek
    return d


def tod_multiplier(hour: pd.Series, tariff: dict) -> np.ndarray:
    def inside(windows):
        m = np.zeros(len(hour), dtype=bool)
        for a, b in windows:
            ha, hb = int(a[:2]) + int(a[3:]) / 60, int(b[:2]) + int(b[3:]) / 60
            m |= ((hour >= ha) & (hour < hb)).to_numpy() if ha <= hb else ((hour >= ha) | (hour < hb)).to_numpy()
        return m
    mult = np.ones(len(hour))
    mult[inside(tariff["peak_hours"])] = 1 + tariff["peak_surcharge_pct"] / 100
    mult[inside(tariff["offpeak_hours"])] = 1 - tariff["offpeak_rebate_pct"] / 100
    return mult


def pf_penalty_pct(pf: float) -> float:
    """TNERC low-PF compensation as % of consumption charges: 1%/0.01 (0.90-0.85), 1.5%/0.01 (0.85-0.75), 2%/0.01 below."""
    if pf >= 0.90:
        return 0.0
    pct = min(0.90 - pf, 0.05) / 0.01 * 1.0
    if pf < 0.85:
        pct += min(0.85 - pf, 0.10) / 0.01 * 1.5
    if pf < 0.75:
        pct += (0.75 - pf) / 0.01 * 2.0
    return pct


def analyse(d: pd.DataFrame, tariff: dict) -> dict:
    rate = tariff["energy_inr_per_kwh"]
    mult = tod_multiplier(d["hour"], tariff)
    d["inr"] = d["kwh"] * rate * mult
    total_kwh = float(d["kwh"].sum())
    blocks = d.set_index("start")[["kwh", "kvarh_lag"]].resample("30min").sum()
    blocks["kva"] = np.sqrt(blocks["kwh"] ** 2 + blocks["kvarh_lag"] ** 2) / 0.5

    out = {"data": {
        "source": "UCI Steel Industry Energy Consumption (DAEWOO Steel Co. Ltd, Gwangyang, South Korea), "
                  "Sathishkumar, Shin & Cho 2021, DOI 10.24432/C52G8C, CC BY 4.0",
        "period": f"{d['start'].min():%d %b %Y} to {d['start'].max():%d %b %Y}",
        "readings": int(len(d)), "interval_minutes": 15, "days": int(d["date_only"].nunique()),
        "missing_or_out_of_order_intervals": int(d.attrs["gaps"]),
        "note": "Main meter only: no production counts or machine meters. Rupee figures apply the "
                "Tamil Nadu HT I-A tariff to this plant's readings."},
        "profile": {
            "annual_kwh": round(total_kwh), "average_kw": round(float(d["kw"].mean()), 1),
            "production_load_kw_weekday_10_to_11": round(float(d[(d["dow"] < 5) & (d["start"].dt.hour == 10)]["kw"].mean()), 1),
            "night_floor_kw_median_02_to_07": round(float(d[d["start"].dt.hour.between(2, 6)]["kw"].median()), 1),
            "energy_cost_under_tn_tariff_inr": round(float(d["inr"].sum())),
        }}

    # ---- 1. power factor + capacitor switching
    low = d["kw"] < LOW_LOAD_KW
    prod = ~low
    monthly = []
    for m, g in d.groupby("month"):
        pf_m = float(g["kwh"].sum() / np.sqrt(g["kwh"].sum() ** 2 + g["kvarh_lag"].sum() ** 2))
        monthly.append({"month": int(m), "pf": round(pf_m, 3),
                        "penalty_inr": round(pf_penalty_pct(pf_m) / 100 * float(g["inr"].sum()))})
    prod_pf = d.loc[prod, "kwh"] / np.sqrt(d.loc[prod, "kwh"] ** 2 + d.loc[prod, "kvarh_lag"] ** 2)
    need = (d.loc[prod, "kvar_lag"] - d.loc[prod, "kw"] * np.tan(np.arccos(0.98))).clip(lower=0)
    lunch = d[(d["dow"] < 5) & (d["start"].dt.hour == 12)]
    out["capacitors"] = {
        "annual_pf": round(float(total_kwh / np.sqrt(total_kwh ** 2 + d["kvarh_lag"].sum() ** 2)), 3),
        "months_below_0_90": sum(1 for x in monthly if x["pf"] < 0.90),
        "production_hours_below_0_90": round(float((prod_pf < 0.90).sum() * INTERVAL_H)),
        "production_hours_total": round(float(prod.sum() * INTERVAL_H)),
        "extra_kvar_needed_in_production_to_reach_0_98_p95": int(np.ceil(float(need.quantile(0.95)) / 25) * 25),
        "pf_penalty_under_tn_tariff_inr_per_year": round(sum(x["penalty_inr"] for x in monthly)),
        "share_of_leading_kvarh_when_load_below_50kw_pct": round(100 * float(d.loc[low, "kvarh_lead"].sum() / d["kvarh_lead"].sum()), 1),
        "share_of_time_below_50kw_pct": round(100 * float(low.mean()), 1),
        "weekday_lunch_12_to_13": {"load_kw": round(float(lunch["kw"].mean()), 1),
                                   "leading_kvar": round(float(lunch["kvar_lead"].mean()), 1),
                                   "lagging_kvar": round(float(lunch["kvar_lag"].mean()), 1)},
        "leading_kvarh_per_year": round(float(d["kvarh_lead"].sum())),
        "monthly": monthly,
        "finding": "Under-compensated while machines run (power factor below 0.90 in 7 of 12 months), over-compensated "
                   "when they stop (leading kVAr at lunch, after the shift and at weekends). This pattern is consistent "
                   "with a fixed capacitor bank that never switches. An automatic (APFC) panel fixes both.",
    }

    # ---- 2. maximum demand
    blocks["month"] = blocks.index.month
    trim, months = 0.0, {}
    for m, g in blocks.groupby("month"):
        v = g["kva"].sort_values(ascending=False).to_numpy()
        trim += v[0] - v[3]
        months[int(m)] = {"peak_kva": round(float(v[0]), 1), "fourth_highest_kva": round(float(v[3]), 1)}
    out["max_demand"] = {
        "annual_peak_kva": round(float(blocks["kva"].max()), 1),
        "monthly": months,
        "demand_charge_saving_if_top_3_half_hours_avoided_inr_per_year": round(trim * tariff["demand_inr_per_kva_month"]),
        "finding": "Each month's demand charge is set by its single worst half-hour. Avoiding just the 3 worst half-hours "
                   "a month (by staggering start-ups) lowers the billed demand to the 4th-highest. Saving applies only "
                   "where billed demand is above the 90% contract-demand floor.",
    }

    # ---- 3. time-of-day exposure
    out["time_of_day"] = {
        "share_of_kwh_in_tn_peak_windows_pct": round(100 * float(d.loc[mult > 1, "kwh"].sum()) / total_kwh, 1),
        "peak_surcharge_inr_per_year": round(float((d["inr"] - d["kwh"] * rate)[mult > 1].sum())),
        "note": "Exposure, not a saving: shifting any of it depends on the production plan.",
    }

    # ---- 4. baseline + anomaly detection (daily)
    day = d.groupby("date_only").agg(kwh=("kwh", "sum"), dow=("dow", "first"), month=("month", "first")).reset_index()
    X = pd.get_dummies(day["dow"].astype(str), prefix="dow").astype(float).drop(columns="dow_0")
    X["const"] = 1.0
    train = day["month"] <= 6
    coef, *_ = np.linalg.lstsq(X[train].to_numpy(), day.loc[train, "kwh"].to_numpy(), rcond=None)
    day["expected"] = X.to_numpy() @ coef
    resid = day["kwh"] - day["expected"]
    cv_test = float(np.sqrt((resid[~train] ** 2).mean()) / day.loc[~train, "kwh"].mean() * 100)
    day["z"] = resid / float(resid[train].std())
    flagged = day[day["z"].abs() > 2.5]
    rows = []
    for r in flagged.itertuples():
        ds = str(r.date_only)
        label = KOREA_2018_HOLIDAYS.get(ds)
        if label is None and r.z < 0 and ds.startswith("2018-08-0"):
            label = "likely summer shutdown"
        if label is None and r.z < 0 and ds == "2018-12-31":
            label = "likely year-end shutdown"
        rows.append({"date": ds, "weekday": pd.Timestamp(ds).day_name(), "actual_kwh": round(float(r.kwh)),
                     "expected_kwh": round(float(r.expected)), "direction": "low" if r.z < 0 else "high",
                     "explained_by": label})
    lows = [x for x in rows if x["direction"] == "low"]
    highs = [x for x in rows if x["direction"] == "high"]
    out["anomalies"] = {
        "model": "daily kWh by day of week, fitted Jan-Jun 2018, tested Jul-Dec 2018; flag at |z| > 2.5",
        "days_flagged": len(rows),
        "low_days": len(lows), "low_days_matching_holidays_or_shutdowns": sum(1 for x in lows if x["explained_by"]),
        "high_days": len(highs),
        "flagged": rows,
        "calendar_only_baseline_cv_rmse_test_pct": round(cv_test, 1),
        "lesson": "Without production counts, a calendar-only baseline misses too much (CV(RMSE) well above the "
                  "ASHRAE Guideline 14 limit), which is why GreenGauge ties energy to castings produced.",
    }

    # ---- 5. carbon
    implied = float(d["co2_t"].sum() * 1000 / total_kwh)
    out["carbon"] = {
        "dataset_reported_co2_t": round(float(d["co2_t"].sum()), 1),
        "implied_grid_factor_kg_per_kwh": round(implied, 3),
        "co2_t_at_indian_grid_factor_0_710": round(total_kwh * 0.710 / 1000, 1),
    }
    return out


def charts(d: pd.DataFrame, res: dict, out: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, muted, green, amber, grid = "#0F1A12", "#4E6154", "#2F9E48", "#D98A00", "#D5DDD6"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.edgecolor": grid,
                         "axes.labelcolor": muted, "xtick.color": muted, "ytick.color": muted})
    wk = d[d["dow"] < 5].groupby("hour")[["kw", "kvar_lead", "kvar_lag"]].mean()

    fig, ax = plt.subplots(figsize=(10, 4.4), dpi=150)
    ax.fill_between(wk.index, wk["kvar_lead"], step="post", color=amber, alpha=0.35, lw=0)
    ax.step(wk.index, wk["kvar_lead"], where="post", color=amber, lw=1.8, label="Leading kVAr: capacitors over-correcting")
    ax.step(wk.index, wk["kw"], where="post", color=green, lw=2.2, label="Load (kW)")
    ax.set_xlim(0, 24); ax.set_xticks(range(0, 25, 3), [f"{h:02d}:00" for h in range(0, 25, 3)])
    ax.set_ylim(0, 345)
    ax.set_ylabel("kW / kVAr (weekday average)")
    ax.grid(axis="y", color=grid, lw=0.8); ax.spines[["top", "right"]].set_visible(False)
    l = res["capacitors"]["weekday_lunch_12_to_13"]
    ax.annotate(f"Lunch: load {l['load_kw']:.0f} kW,\ncapacitors push {l['leading_kvar']:.0f} kVAr",
                xy=(12.55, l["leading_kvar"] - 4), xytext=(2.2, 135), color=ink, fontsize=10,
                arrowprops=dict(arrowstyle="->", color=muted))
    ax.annotate("Shift ends", xy=(21.1, 70), xytext=(21.6, 125), color=ink, fontsize=10, ha="center",
                arrowprops=dict(arrowstyle="->", color=muted))
    ax.set_title("Real steel plant, 2018: the capacitors never switch off", loc="left", color=ink, fontsize=13, fontweight="bold")
    ax.legend(frameon=False, loc="upper left", ncol=2, fontsize=10)
    fig.text(0.01, 0.01, "Data: UCI Steel Industry Energy Consumption (DAEWOO Steel), CC BY 4.0. Weekday averages by 15 minutes.",
             fontsize=8, color=muted)
    fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(out / "real_capacitors.png"); plt.close(fig)

    day = d.groupby("date_only")["kwh"].sum()
    flags = {pd.Timestamp(x["date"]): x for x in res["anomalies"]["flagged"]}
    fig, ax = plt.subplots(figsize=(10, 4.0), dpi=150)
    ax.bar(pd.to_datetime(day.index), day.values, width=1.0, color="#B9C9BE")
    for t, x in flags.items():
        ax.bar(t, x["actual_kwh"], width=2.5, color=amber if x["direction"] == "high" else "#1F6FB2")
    ax.set_ylabel("kWh per day"); ax.grid(axis="y", color=grid, lw=0.8); ax.spines[["top", "right"]].set_visible(False)
    ax.set_title("Days GreenGauge flagged: holiday shutdowns (blue) and unexplained spikes (orange)",
                 loc="left", color=ink, fontsize=12, fontweight="bold")
    fig.text(0.01, 0.01, "Data: UCI Steel Industry Energy Consumption (DAEWOO Steel), CC BY 4.0.", fontsize=8, color=muted)
    fig.tight_layout(rect=(0, 0.03, 1, 1)); fig.savefig(out / "real_anomalies.png"); plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--out", default=str(ROOT / "validation"))
    args = ap.parse_args()
    tariff = yaml.safe_load((ROOT / "config" / "analytics.yaml").read_text())["tariff"]
    d = load(args.csv)
    res = analyse(d, tariff)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "real_data_results.json").write_text(json.dumps(res, indent=2))
    charts(d, res, out)
    print(json.dumps({k: v for k, v in res.items()}, indent=1, default=str)[:6000])


if __name__ == "__main__":
    main()
