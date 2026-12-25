#!/usr/bin/env python3
"""
GreenGauge checks on a REAL factory: one year of 15-minute meter data for 43 assets.

Dataset: Flynn, Murphy, Walsh & Riordan (2026), "An Open Industrial Energy Dataset with Asset-Level
Measurements and High-Coverage 15-Minute Aggregates from a Manufacturing Facility", Data 11(5):101,
doi:10.3390/data11050101. Data: doi:10.5281/zenodo.19180972, CC BY 4.0.
A medium-scale manufacturing site in Ireland (~150 staff): hydraulic presses, compressors,
air handling, extraction, mixers, robots; grid-import and PV meters. 31 Dec 2024 - 31 Dec 2025.

What we compute (no production counts in the data, so nothing "per unit"):
  1. when the plant produces, from the presses' combined load
  2. machines left running while production is stopped (nights/weekends): energy, rupees, CO2
  3. compressors' load with no production (compressed-air leaks / left on)
  4. demand profile: the half-hours that set the peak
  5. phase-load imbalance on motor loads (a maintenance flag)
Rupees apply the Tamil Nadu HT I-A tariff (TNERC T.O. 6 of 2025) as if this plant were in Tamil Nadu,
CO2 the CEA v22.0 grid factor (0.675 kg/kWh, FY 2025-26). Window: 23 May - 31 Dec 2025, the period when
the grid-import and compressor meters were all live; yearly figures scale that window to 365 days.

  python tools/real_data/factory_ireland.py path/to/dataset_folder --out validation
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
CFG = yaml.safe_load((ROOT / "config" / "analytics.yaml").read_text())
TAR = CFG["tariff"]
EF = TAR["emission_factor_kg_per_kwh"]
WINDOW = ("2025-05-23", "2026-01-01")
PRODUCING_KW = 40          # presses' combined load above this = the line is producing
WEEK = "2025-10-13"         # the week drawn in the chart (Monday)
MIN_STOP_HOURS = 2         # only count stops at least this long
GRACE_MIN = 30             # allowed run-on after the line stops

# What should be switched off when the line has stopped for 2+ hours.
SHOULD_STOP = {
    "CompressedAir": "Compressors (stop, or isolate the header, when the line is stopped)",
    "HVAC_AirExtraction": "Air extraction fans (process extraction, not needed with presses stopped)",
    "Press_Main": "Hydraulic presses idling (pump running, no pressing)",
    "Press_Drive": "Press drives idling",
    "Press_IntegratedAutomationCell": "Press automation cell idling",
    "ProcessMixing": "Mixers",
}
# Shown for context but NOT counted as avoidable (may be needed at night: ventilation, heating, lighting...).
CONTEXT_ONLY = {"HVAC_AHU", "Utilities", "Automation_Handling", "Automation_Robot", "Press_Heating", "HVAC_HeatPump"}


def tod_mult(hours: np.ndarray) -> np.ndarray:
    def inside(windows):
        m = np.zeros(len(hours), dtype=bool)
        for a, b in windows:
            ha, hb = int(a[:2]) + int(a[3:]) / 60, int(b[:2]) + int(b[3:]) / 60
            m |= (hours >= ha) & (hours < hb) if ha <= hb else (hours >= ha) | (hours < hb)
        return m
    m = np.ones(len(hours))
    m[inside(TAR["peak_hours"])] = 1 + TAR["peak_surcharge_pct"] / 100
    m[inside(TAR["offpeak_hours"])] = 1 - TAR["offpeak_rebate_pct"] / 100
    return m


def load(folder: Path):
    import pyarrow.dataset as pds
    d = pds.dataset(folder / "data_parquet", format="parquet", partitioning="hive")
    df = d.to_table(columns=["AssetId", "Phase", "window_start_utc", "WindowStartLocal", "Energy_kWh_15m",
                             "IsReliableWindow"]).to_pandas()
    assets = pd.read_csv(folder / "metadata" / "AssetList.csv", encoding="utf-8-sig").set_index("asset_id")
    df["t"] = pd.to_datetime(df["window_start_utc"])
    df["kw"] = df["Energy_kWh_15m"] * 4
    # use only windows the dataset itself marks reliable (gaps are left as gaps, never filled)
    df.loc[df["IsReliableWindow"] != 1, "kw"] = np.nan
    return df, assets


def analyse(df: pd.DataFrame, assets: pd.DataFrame) -> tuple[dict, dict]:
    a = df[(df["Phase"] == "ALL") & (df["t"] >= WINDOW[0]) & (df["t"] < WINDOW[1])]
    kw = a.pivot_table(index="t", columns="AssetId", values="kw")
    kw = kw.asfreq("15min")
    local = kw.index.tz_localize("UTC").tz_convert("Europe/Dublin")
    hours = (local.hour + local.minute / 60).to_numpy()
    mult = tod_mult(hours)
    rate = TAR["energy_inr_per_kwh"] * mult
    days = (kw.index[-1] - kw.index[0]).total_seconds() / 86400 + 1 / 96
    year = 365 / days

    types = assets["asset_type"]
    presses = [c for c in kw.columns if types[c] in ("Press_Main", "Press_Drive", "Press_IntegratedAutomationCell")]
    press_kw = kw[presses].sum(axis=1, min_count=1)
    producing = press_kw > PRODUCING_KW

    # sustained stops: runs of not-producing >= MIN_STOP_HOURS, minus a grace period at the start
    stop = ~producing
    run_id = (stop != stop.shift()).cumsum()
    run_len = stop.groupby(run_id).transform("size") * 0.25
    pos = stop.groupby(run_id).cumcount() * 15
    stopped = stop & (run_len >= MIN_STOP_HOURS) & (pos >= GRACE_MIN)

    grid = kw["mi_a"]
    plant_kwh = float((grid * 0.25).sum())
    coverage = float(grid.notna().mean() * 100)
    profile = {
        "grid_import_kwh_in_window": round(plant_kwh),
        "grid_import_kwh_per_year": round(plant_kwh * year / (coverage / 100)),
        "average_kw": round(float(grid.mean()), 1),
        "grid_meter_reliable_coverage_pct": round(coverage, 1),
        "share_of_time_producing_pct": round(float(producing.mean() * 100), 1),
        "share_of_time_in_sustained_stops_pct": round(float(stopped.mean() * 100), 1),
        "plant_load_when_stopped_median_kw": round(float(grid[stopped].median()), 1),
        "plant_load_when_producing_median_kw": round(float(grid[producing].median()), 1),
        "schedule_seen": "Production runs 24 hours Monday 06:00 to early Saturday, a partial Saturday day shift, "
                         "and stops overnight Saturday and most of Sunday.",
    }

    rows, total = [], {"kwh": 0.0, "inr": 0.0}
    for c in kw.columns:
        t = types[c]
        if t not in SHOULD_STOP and t not in CONTEXT_ONLY:
            continue
        x = kw[c].where(stopped)
        e = x * 0.25
        kwh = float(e.sum())
        if kwh < 50:
            continue
        inr = float((e * rate).sum())
        avoidable = t in SHOULD_STOP
        rows.append({"asset": c, "type": t, "counted_as_avoidable": avoidable,
                     "what": SHOULD_STOP.get(t, "context only: may be needed when the line is stopped"),
                     "avg_kw_when_stopped": round(float(x.mean()), 2),
                     "kwh_in_window": round(kwh), "kwh_per_year": round(kwh * year),
                     "inr_per_year": round(inr * year), "co2_t_per_year": round(kwh * year * EF / 1000, 1)})
        if avoidable:
            total["kwh"] += kwh
            total["inr"] += inr
    rows.sort(key=lambda r: -r["kwh_per_year"])
    stopped_hours = float(stopped.sum() * 0.25)

    comp = [c for c in kw.columns if types[c] == "CompressedAir"]
    comp_kw = kw[comp].sum(axis=1, min_count=1)
    comp_prod = float(comp_kw[producing].median())
    comp_stop = float(comp_kw[stopped].median())
    compressors = {
        "assets": comp, "median_kw_producing": round(comp_prod, 1), "median_kw_stopped": round(comp_stop, 1),
        "stopped_load_as_share_of_producing_pct": round(comp_stop / comp_prod * 100, 0),
        "kwh_per_year_while_stopped": round(float((comp_kw[stopped] * 0.25).sum() * year)),
        "finding": (f"With the presses stopped, the two compressors still draw {comp_stop:.0f} kW, "
                    f"{comp_stop / comp_prod * 100:.0f}% of their load during production. With no air being used, "
                    "that is air escaping through leaks or tools left on, or compressors that should be off."),
    }

    # demand: 30-minute blocks of grid import
    blocks = grid.resample("30min").mean().dropna()
    bl = pd.DataFrame({"kw": blocks})
    bl["month"] = bl.index.month
    monthly = []
    for m, g in bl.groupby("month"):
        top = g["kw"].nlargest(4)
        monthly.append({"month": int(m), "peak_kw": round(float(top.iloc[0]), 1),
                        "fourth_kw": round(float(top.iloc[-1]), 1)})
    demand = {"annual_peak_kw_30min": round(float(blocks.max()), 1),
              "median_kw_30min": round(float(blocks.median()), 1),
              "peak_to_median": round(float(blocks.max() / blocks.median()), 2),
              "monthly": monthly,
              "note": "The data has kW but not kVA, so demand charges (billed per kVA in Tamil Nadu) are not priced here."}

    # phase-load imbalance on motor loads (needs the per-phase rows)
    ph = df[(df["Phase"].isin(["L1", "L2", "L3"])) & (df["t"] >= WINDOW[0]) & (df["t"] < WINDOW[1])]
    imb = []
    for c in comp + presses + [x for x in kw.columns if types[x] in ("HVAC_AirExtraction", "ProcessMixing")]:
        p = ph[ph["AssetId"] == c].pivot_table(index="t", columns="Phase", values="kw")
        if p.shape[1] < 3:
            continue
        p = p[(p.sum(axis=1) > 3)].dropna()
        if len(p) < 500:
            continue
        mean = p.mean(axis=1)
        v = (p.sub(mean, axis=0).abs().max(axis=1) / mean * 100)
        monthly_v = v.groupby(v.index.month).median()
        imb.append({"asset": c, "type": types[c], "median_imbalance_pct": round(float(v.median()), 1),
                    "first_month_pct": round(float(monthly_v.iloc[0]), 1),
                    "last_month_pct": round(float(monthly_v.iloc[-1]), 1)})
    imb.sort(key=lambda r: -r["median_imbalance_pct"])

    out = {
        "data": {"source": "Flynn, Murphy, Walsh & Riordan (2026), Data 11(5):101, doi:10.3390/data11050101; "
                           "dataset doi:10.5281/zenodo.19180972, CC BY 4.0",
                 "facility": "Medium-scale manufacturing site in Ireland, ~150 staff, 43 metered assets",
                 "window": f"{kw.index[0]:%d %b %Y} to {kw.index[-1]:%d %b %Y} ({days:.0f} days, 15-minute data)",
                 "scaled_to_year_by": round(year, 3),
                 "assumptions": [
                     f"'Producing' = the presses' combined load above {PRODUCING_KW} kW.",
                     f"A stop counts only if it lasts {MIN_STOP_HOURS} h or more; the first {GRACE_MIN} min are allowed.",
                     "Rupees: Tamil Nadu HT I-A, Rs 7.50/kWh with time-of-day rates (TNERC T.O. 6 of 2025), "
                     "applied at the plant's local clock time.",
                     f"CO2: CEA CO2 Baseline Database v22.0, {EF} kg/kWh (FY 2025-26).",
                     "Avoidable = compressors, extraction fans, presses and mixers running during sustained stops. "
                     "Ventilation, heating, lighting and similar loads are shown but not counted."]},
        "profile": profile,
        "left_running": {"stopped_hours_in_window": round(stopped_hours),
                         "avoidable_kwh_per_year": round(total["kwh"] * year),
                         "avoidable_inr_per_year": round(total["inr"] * year),
                         "avoidable_co2_t_per_year": round(total["kwh"] * year * EF / 1000, 1),
                         "avoidable_share_of_grid_import_pct": round(total["kwh"] / plant_kwh * 100, 1),
                         "by_asset": rows},
        "compressors": compressors,
        "demand": demand,
        "phase_imbalance": imb[:8],
    }
    series = {"kw": kw, "producing": producing, "stopped": stopped, "comp_kw": comp_kw, "local": local}
    return out, series


def charts(series: dict, out: dict, folder: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    kw, local = series["kw"], series["local"]
    # one representative week: the week of 3 Nov 2025 (Mon-Sun)
    start = pd.Timestamp(WEEK, tz="Europe/Dublin")
    sel = (local >= start) & (local < start + pd.Timedelta(days=7))
    x = local[sel]
    fig, ax = plt.subplots(figsize=(12, 4.2), dpi=150)
    fig.patch.set_facecolor("white")
    ax.plot(x, kw["mi_a"][sel], color="#1B6B34", lw=1.2, label="Whole factory (grid import), kW")
    ax.plot(x, series["comp_kw"][sel], color="#E0861A", lw=1.2, label="Two compressors, kW")
    st = series["stopped"][sel].to_numpy()
    ax.fill_between(x, 0, kw["mi_a"][sel].max() * 1.05, where=st, color="#E0861A", alpha=0.10, step="mid",
                    label="Presses stopped (2 h or more)")
    ax.set_ylabel("kW")
    ax.set_title(f"Real factory, week of {start:%d %b %Y}: the compressors keep running when production stops",
                 fontsize=11, loc="left")
    ax.legend(loc="upper right", fontsize=8, frameon=False, ncol=3)
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, kw["mi_a"][sel].max() * 1.12)
    fig.text(0.01, 0.01, "Data: Flynn et al. 2026, doi:10.5281/zenodo.19180972 (CC BY 4.0). 15-minute meter readings.",
             fontsize=7, color="#555")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(folder / "real_factory_week.png")
    plt.close(fig)

    rows = [r for r in out["left_running"]["by_asset"] if r["counted_as_avoidable"]][:8]
    fig, ax = plt.subplots(figsize=(8, 3.6), dpi=150)
    names = [f"{r['asset']} ({r['type'].replace('_', ' ')})" for r in rows][::-1]
    vals = [r["inr_per_year"] / 1e5 for r in rows][::-1]
    ax.barh(names, vals, color="#2E8B57")
    for i, v in enumerate(vals):
        ax.text(v, i, f"  Rs {v:.2f} L", va="center", fontsize=8)
    ax.set_xlabel("Rs lakh per year at the Tamil Nadu HT tariff")
    ax.set_title("Machines left running while production was stopped", fontsize=11, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_xlim(0, max(vals) * 1.35)
    fig.tight_layout()
    fig.savefig(folder / "real_factory_left_running.png")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", help="unzipped dataset folder (contains data_parquet/ and metadata/)")
    ap.add_argument("--out", default=str(ROOT / "validation"))
    args = ap.parse_args()
    folder = Path(args.out)
    folder.mkdir(parents=True, exist_ok=True)
    df, assets = load(Path(args.dataset))
    out, series = analyse(df, assets)
    (folder / "real_factory_results.json").write_text(json.dumps(out, indent=2))
    charts(series, out, folder)
    print(json.dumps({k: out[k] for k in ("profile", "compressors")}, indent=2))
    lr = out["left_running"]
    print("avoidable per year:", lr["avoidable_kwh_per_year"], "kWh, Rs", lr["avoidable_inr_per_year"],
          ",", lr["avoidable_co2_t_per_year"], "t CO2,", lr["avoidable_share_of_grid_import_pct"], "% of import")


if __name__ == "__main__":
    main()
