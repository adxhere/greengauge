# Real factory meter data for the replay

`factory/` holds two weeks (10–23 November 2025, plant wall-clock time) of a real manufacturing site's meters,
one row per minute, in the format the meter emulator replays (`meter/meter_server.py`).

**Source:** Flynn, Murphy, Walsh & Riordan (2026), "An asset-level energy dataset from a medium-scale
manufacturing facility", *Data* 11(5):101, doi:10.3390/data11050101. Dataset: doi:10.5281/zenodo.19180972.
Licence: **CC BY 4.0** (redistributed here, reformatted, with attribution).

| GreenGauge meter | Dataset asset |
|---|---|
| main_incomer (unit 1) | mi_a (grid import) |
| compressor_1, compressor_2 | comp_a, comp_b |
| extraction_fan | ex_b |
| press_1 … press_4 | p_k, p_b, p_i, p_l |
| mixer | mix_a |
| air_handler | ahu_a |

How it was made (`tools/build_replay.py`):

- kW = the dataset's 15-minute energy × 4, held for each minute of that window. Phase registers carry the
  dataset's per-phase kW (L1/L2/L3), so phase-load imbalance uses real per-phase data.
- Not in the dataset, so sent as "not available": power factor, kVAr, kVA, voltage, temperature, production counts.
- "Producing" = all 14 presses together above 40 kW; stops of 2 hours or more count as after hours.
- The plant's wall-clock time is kept and read as Indian time, so Tamil Nadu time-of-day rates fall on the same hours.

Rebuild: `python tools/build_replay.py path/to/unzipped_dataset --start 2025-11-10 --days 14 --out replay_data/factory`
