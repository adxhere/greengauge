#!/usr/bin/env python3
"""Resample the HIPE 5-second smart-meter files to one-minute means (only the columns GreenGauge uses).

HIPE: Bischof, Trittenbach, Vollmer, Werle, Blank & Boehm (2018), "HIPE - an Energy-Status-Data Set from
Industrial Production", ACM e-Energy, doi:10.1145/3208903.3210278. Data: doi:10.5281/zenodo.14054902, CC BY 4.0.
Some phases have reversed current transformers (negative power); the data description says absolute values
are correct, so power, current and power-factor magnitudes are used.

  python tools/real_data/hipe_to_minutes.py path/to/hipe_csv_folder out_folder
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

src, dst = Path(sys.argv[1]), Path(sys.argv[2])
dst.mkdir(parents=True, exist_ok=True)
for f in sorted(src.glob("*.csv")):
    machine = f.name.split("_PhaseCount")[0]
    head = pd.read_csv(f, nrows=0).columns
    want = ["SensorDateTime", "P_kW", "Q_kvar", "S_kVA", "I1_A", "I2_A", "I3_A", "L_F", "L1_F", "THD_I1_F", "V1_V"]
    cols = [c for c in want if c in head]
    if "L_F" in cols and "L1_F" in cols:      # three-phase meter: use the total power factor
        cols.remove("L1_F")
    parts = []
    for ch in pd.read_csv(f, usecols=cols, chunksize=200_000):
        ch["t"] = pd.to_datetime(ch["SensorDateTime"], utc=True, format="ISO8601")
        ch = ch.drop(columns=["SensorDateTime"]).set_index("t")
        parts.append(ch.abs().resample("1min").mean())
    m = pd.concat(parts).groupby(level=0).mean()
    m = m.rename(columns={"L_F": "pf", "L1_F": "pf"})
    m["machine"] = machine
    m.to_parquet(dst / f"{machine}.parquet")
    print(machine, len(m), m.index.min(), m.index.max(), "mean kW %.2f" % m["P_kW"].mean())
