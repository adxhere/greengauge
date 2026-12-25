#!/usr/bin/env python3
"""
Build a replay of a REAL factory for the GreenGauge pipeline (meter emulator -> gateway -> MQTT -> database).

Source: the open asset-level dataset from a ~150-person manufacturing site in Ireland
(Flynn, Murphy, Walsh & Riordan 2026, Data 11(5):101, doi:10.3390/data11050101;
data doi:10.5281/zenodo.19180972, CC BY 4.0). It records each machine's energy every 15 minutes.

What this does, and what it does NOT invent:
  * kW per meter = the dataset's 15-minute energy x 4, held for each minute of that window (the data has no
    finer detail). Windows the dataset marks unreliable are left out (the minute rows carry the last good value
    only within the same window; whole missing windows become gaps).
  * Phase load: the dataset's per-phase kW (L1/L2/L3) goes into the meter's three phase registers, so the
    imbalance check works on real per-phase data. The registers are labelled ia/ib/ic but hold kW per phase.
  * Power factor, kVAr, voltage, temperature: NOT in the dataset, so they are sent as "not measured" (NaN).
  * Production state: from the presses' combined load (above 40 kW = producing). Shift names come from the clock.
  * Units produced: NOT in the dataset. They come only from the supervisor's entries (POST /api/production).
  * Clock: the plant's local wall-clock time is kept, and read as Indian time so the Tamil Nadu time-of-day
    tariff applies to the same hours of the day ("as if this plant were in Tamil Nadu").

  python tools/build_replay.py path/to/dataset_folder --start 2025-11-10 --days 14 --out replay_data/factory
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
PRODUCING_KW = 40


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset")
    ap.add_argument("--start", default="2025-11-10")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--out", default=str(ROOT / "data" / "real" / "replay"))
    args = ap.parse_args()

    import pyarrow.dataset as pds
    cfg = yaml.safe_load((ROOT / "config" / "devices.yaml").read_text())
    devices = cfg["devices"]
    src = {d["name"]: d["source_asset"] for d in devices}
    press_ids = cfg["production_signal"]["assets"]
    need = sorted(set(src.values()) | set(press_ids))

    ds = pds.dataset(Path(args.dataset) / "data_parquet", format="parquet", partitioning="hive")
    tb = ds.to_table(columns=["AssetId", "Phase", "WindowStartLocal", "Energy_kWh_15m", "IsReliableWindow"],
                     filter=pds.field("AssetId").isin(need)).to_pandas()
    tb["kw"] = tb["Energy_kWh_15m"] * 4
    tb.loc[tb["IsReliableWindow"] != 1, "kw"] = np.nan
    # keep the wall-clock time, read it as Indian time
    tb["wall"] = tb["WindowStartLocal"].dt.tz_localize(None)
    start = pd.Timestamp(args.start)
    end = start + pd.Timedelta(days=args.days)
    tb = tb[(tb["wall"] >= start) & (tb["wall"] < end)]

    def series(asset, phase="ALL"):
        s = tb[(tb["AssetId"] == asset) & (tb["Phase"] == phase)].set_index("wall")["kw"]
        s = s[~s.index.duplicated()].reindex(pd.date_range(start, end, freq="15min", inclusive="left"))
        return s

    minutes = pd.date_range(start, end, freq="1min", inclusive="left")

    def to_min(s):          # hold each 15-minute value for its 15 minutes
        return s.reindex(minutes, method="ffill", limit=14)

    press = sum(to_min(series(a)).fillna(0) for a in press_ids)
    producing = press > PRODUCING_KW
    hour = minutes.hour
    shift_by_clock = np.where((hour >= 6) & (hour < 14), "A", np.where((hour >= 14) & (hour < 22), "B", "C"))
    # sustained stops (2 h+) count as "after hours"; shorter dips are breaks inside a shift
    stop = ~producing
    run_id = (stop != np.roll(stop, 1)).cumsum()
    run_len = pd.Series(stop).groupby(run_id).transform("size").to_numpy()
    after_hours = stop & (run_len >= 120)
    shift = np.where(after_hours, "", shift_by_clock)

    ts = minutes.tz_localize("Asia/Kolkata").tz_convert("UTC")
    stamp = [t.isoformat() for t in ts]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    inc_dev = next(d for d in devices if d["type"] == "incomer")
    inc_kw = to_min(series(inc_dev["source_asset"]))
    phases = {p: to_min(series(inc_dev["source_asset"], p)) for p in ("L1", "L2", "L3")}
    inc = pd.DataFrame({
        "timestamp": stamp, "kw": inc_kw.to_numpy(), "kvar": np.nan, "kva": np.nan, "pf": np.nan,
        "voltage": np.nan, "ia": phases["L1"].to_numpy(), "ib": phases["L2"].to_numpy(), "ic": phases["L3"].to_numpy(),
        "ambient_c": np.nan, "shift": shift, "producing": producing.to_numpy(), "pieces": 0})
    inc.to_csv(out / "incomer.csv.gz", index=False, float_format="%.3f")

    rows = []
    for d in devices:
        if d["type"] == "incomer":
            continue
        a = d["source_asset"]
        kw = to_min(series(a))
        ph = {p: to_min(series(a, p)) for p in ("L1", "L2", "L3")}
        full = series(a).quantile(0.90)
        idle_below = max(0.3, 0.35 * full) if full == full else 0.3
        status = np.where(kw.fillna(0) < 0.3, "off", np.where(kw < idle_below, "idle", "running"))
        rows.append(pd.DataFrame({"timestamp": stamp, "machine": d["name"], "kw": kw.to_numpy(), "kvar": np.nan,
                                  "ia": ph["L1"].to_numpy(), "ib": ph["L2"].to_numpy(), "ic": ph["L3"].to_numpy(),
                                  "status": status, "loaded_s": np.nan, "fault_label": pd.NA}))
    mac = pd.concat(rows)
    mac.to_csv(out / "machines.csv.gz", index=False, float_format="%.3f")
    summary = {"source": "Flynn et al. 2026, doi:10.5281/zenodo.19180972 (CC BY 4.0)",
               "window_local": f"{start:%Y-%m-%d} to {end:%Y-%m-%d}", "minutes": len(minutes),
               "incomer_kwh": round(float(inc_kw.sum() / 60)), "producing_share_pct": round(float(producing.mean() * 100), 1),
               "after_hours_share_pct": round(float(after_hours.mean() * 100), 1),
               "missing_incomer_minutes": int(inc_kw.isna().sum())}
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
