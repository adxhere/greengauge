# GreenGauge

**Every unit, costed.** Energy, money and carbon per unit produced, for any factory.

GreenGauge clamps meters onto a factory's main incomer and its big machines, and turns the readings into
rupees and CO₂: what each unit made costs in electricity, what was wasted today, which fixes pay back first,
and a carbon statement buyers can use. It started with small foundries and now works for any plant with
motors, compressors, presses, fans or pumps.

**Live demo (snapshot):** https://greengauge-puce.vercel.app · **Demo video:** https://youtu.be/CV93VWj3INs
**Tested on real meters:** two published industrial datasets, full years each ([validation/](validation/README.md)).

```
real factory data ──► Modbus meters ──► edge gateway ──► MQTT ──► ingester ──► TimescaleDB ──► analytics API ──► dashboard
 (replay_data/)        (meter/)          (gateway/)     (mosquitto) (ingest/)    (db/)          (analytics/)      (dashboard/)
                                                                                                     └──► Telegram alerts (EN + Tamil)
```

## What it does

| | |
|---|---|
| Cost, kWh and CO₂ per unit | Plant energy ÷ units produced. Units come from a production counter or the supervisor's shift entry: never assumed. |
| Machines left running | Flags machines and compressors drawing power when production has stopped, with ₹ counting up, and alerts the supervisor on Telegram. |
| Compressed air | No-demand test: compressor load with the line stopped vs while producing (or load/unload time, where the meter reports it). |
| Power factor | kWh ÷ kVAh, the way the DISCOM bills it; Tamil Nadu penalty bands; flags a failing APFC panel. |
| Maximum demand | 30-minute demand vs contract; the half-hours that set the demand bill. |
| Motor health | Phase-load imbalance trend and days to alarm, from per-phase readings. |
| Fixes & payback | Ranked by payback, with capex, ₹/year, kWh/year and t CO₂/year. |
| Carbon statement | Scope 2 kg CO₂ per unit, printable, with the formula and factor on the page. |

## The data in this repo is real

The pipeline replays two weeks (10–23 Nov 2025) of a **real manufacturing site's meters**: the main grid
meter and nine machine sub-meters (two compressors, an extraction fan, four presses, a mixer, an air handler).

- Source: Flynn, Murphy, Walsh & Riordan (2026), *Data* 11(5):101, doi:10.3390/data11050101;
  dataset doi:[10.5281/zenodo.19180972](https://doi.org/10.5281/zenodo.19180972), **CC BY 4.0**.
  A ~150-person site in Ireland, 43 metered assets, 15-minute energy per asset and phase.
- Built with `tools/build_replay.py` (each 15-minute value is held for its 15 minutes). Details in
  [replay_data/README.md](replay_data/README.md).
- **Nothing is made up.** The dataset has no power factor, kVAr, voltage, temperature or production counts,
  so those are sent as "not available" and the dashboard says so. Units produced come only from the
  supervisor's entries (`POST /api/production`, or the box on the dashboard).
- The plant's wall-clock time is read as Indian time, so the Tamil Nadu time-of-day tariff applies to the
  same hours of the day ("as if this plant were in Tamil Nadu"). The 650 kVA contract demand is an
  assumption for the replay (the dataset's peak is 561 kW).

Power factor is tested separately on a real steel plant's year of data (UCI, with kVArh). See
[Results on real data](#results-on-real-data).

## Run it (Docker)

Needs Docker Desktop. From the project folder:

```bash
docker compose up --build
# in a second terminal, load the history up to the demo moment (Sat 22 Nov 2025, 17:00 plant time):
docker compose exec analytics python tools/backfill.py
```

Then open **http://localhost:3000** (dashboard) and **http://localhost:8000/docs** (API).
A new minute of meter data flows through every second (`SPEED=60`). At about 17:45 the presses stop for
the weekend; from 18:15 (after a 30-minute grace) the compressor and presses still running are flagged.

```bash
docker compose exec mqtt mosquitto_sub -t "greengauge/#" -v     # watch live messages
docker compose down        # stop (data kept)
docker compose down -v     # stop and wipe the database
```

Settings: `SPEED` (data-seconds per real second, keep ≤120), `START` (plant time to start the replay from).
Database browser: **http://localhost:8080** (Adminer; server `db`, user/password/database `greengauge`).

### Without Docker

Postgres 16 on port 5433 (load `db/init.sql`), any MQTT broker on 1883 (`pip install amqtt && amqtt` works),
then `MQTT_HOST=127.0.0.1 MODBUS_HOST=127.0.0.1` and run, each in its own terminal:
`python ingest/ingest.py`, `python meter/meter_server.py`, `python gateway/gateway.py`,
`python tools/backfill.py`, `uvicorn analytics.app:app --port 8000`, and `cd dashboard && npm install && npm run dev`.

## Folders

| Folder | What it is |
|---|---|
| `replay_data/` | Real factory meter data (gzip CSV) for the meter emulator |
| `meter/` | Replays the data as live Modbus TCP meters (unit 1 incomer, units 11–19 machine CTs) |
| `gateway/` | Edge gateway: polls the meters, publishes JSON to MQTT |
| `ingest/` | MQTT → TimescaleDB |
| `common/registers.py` | Modbus register map (NaN / 0xFFFF = not measured) |
| `config/devices.yaml` | Which meters to poll and which dataset asset each one replays |
| `config/analytics.yaml` | Site, tariff, emission factor, detection rules, fix costs (all with sources) |
| `db/init.sql` | Tables, including `production_log` for units entered by the supervisor |
| `analytics/` | FastAPI service: every calculation lives in `analytics/engine.py` |
| `dashboard/` | React dashboard: overview, live plant, fixes, plant health, real-data evidence, carbon certificate |
| `alerts/` | Telegram alerts in English and Tamil |
| `tools/` | Replay builder, history backfill, real-data validation, demo snapshot export |
| `validation/` | Results and charts from the two real datasets |

## API

| Endpoint | What it returns |
|---|---|
| `/api/summary` | Everything the home screen needs |
| `/api/overview` | Totals and daily kWh, ₹, kg CO₂ (and per unit, when units are entered) |
| `/api/production` | `POST {"units": 1200}` logs a shift count; `GET` lists entries |
| `/api/idle` | Machines running with no production, in kWh and ₹ |
| `/api/leaks` | Compressed air with no demand |
| `/api/power` | Power factor (if metered), maximum demand, APFC health |
| `/api/motors` | Phase-load imbalance, trend, days to alarm |
| `/api/baseline` | IPMVP-style baseline (needs production counts) |
| `/api/carbon` | Carbon statement: formula, factor and source, avoidable CO₂ |
| `/api/recommendations` | Fixes ranked by payback |
| `/api/alerts`, `/api/live`, `/api/timeseries` | Right now, latest readings, chart data |

Most endpoints take `?days=7`. "Now" is the latest reading in the database, so replayed and live data behave the same.

## Power factor: how the DISCOM bills it (Tamil Nadu first)

The utility's meter records kWh and kVAh. **Average PF for the month = kWh ÷ kVAh.**
Under TNERC Tariff Order No. 6 of 2025 (HT I-A, effective 1 July 2025), PF must be at least 0.90; below that a
compensation charge is added to the month's consumption charges:

| Average PF | Charge |
|---|---|
| 0.90 and above | none (Tamil Nadu has no PF incentive) |
| 0.89 to 0.85 | 1% for each 0.01 below 0.90 |
| 0.84 to 0.75 | 1.5% for each 0.01, counted from 0.90 |
| below 0.75 | 2% for each 0.01, counted from 0.90 |

Worked example: PF 0.80 → 10 steps × 1.5% = **15% more on the energy charges**. On a ₹5 lakh monthly energy bill,
that is ₹75,000 a month. Low PF also raises kVA, and demand is billed at ₹608 per kVA per month.

Elsewhere in India:

| State | How PF is billed (HT industry) |
|---|---|
| Tamil Nadu | Penalty below 0.90 (above); no incentive |
| Gujarat (GERC, from 1 Apr 2026) | 1% of energy charges per 1% below 90% (to 85%), +2% per 1% below 85%; rebate 0.5% per 1% above 95% |
| Kerala (KSEB HT-I(A)) | Incentive 0.5% per 0.01 above 0.95; penalty 0.5% per 0.01 from 0.95 to 0.90, 1% per 0.01 below 0.90 |
| Maharashtra (since Apr 2020), Delhi, Telangana | kVAh billing: low PF directly raises the billed units |

The CEA's *Report on rationalising Fixed Charge* (Aug 2026) recommends kVAh billing, so PF matters more over time.

## Meters: the DISCOM's meter and ours

- The **billing meter** belongs to the DISCOM (or is bought by the consumer and tested by it), is sealed by the
  DISCOM, and the DISCOM may charge meter rent (TN Electricity Supply Code reg. 7). A consumer may add a
  **check meter**, calibrated and sealed by the DISCOM, which is used for billing if the main meter fails.
- **GreenGauge meters are sub-meters** inside the factory's own panel, downstream of the billing meter. They do
  not bill and are not check meters, so as we understand it no DISCOM approval is needed. They read the same
  quantities (kWh, kVAh, kVA, PF), every minute instead of once a month, per machine as well as for the plant.
- Indicative hardware: Modbus energy meters about ₹2,000–9,000 each; a starter kit (incomer meter, 6–8 clamp-on
  CT meters, gateway) about ₹45,000–60,000. Get local quotes.

## Carbon: formula, working, and how GreenGauge cuts it

- **Formula** (Scope 2, location-based, GHG Protocol): CO₂ (kg) = electricity used (kWh) × grid emission factor.
- **Factor:** 0.675 kg CO₂/kWh, all-India weighted average for FY 2025-26, CEA CO₂ Baseline Database v22.0 (Aug 2026).
- **Per unit:** CO₂ ÷ units produced in the same period.
- **Working (real factory, one year):** 36,340 kWh/yr wasted by machines left running × 0.675 = **24.5 t CO₂/yr**
  avoidable, 1.8% of the site's electricity, for timers and interlocks.
- **How it detects:** every minute, each machine's kW is checked against the production state; energy drawn
  with no production, compressors making air for nothing, and the half-hours that set demand are priced in ₹
  and converted to CO₂ with the same factor.
- **How it reduces:** the supervisor gets a Telegram alert while it is happening; the Fixes page ranks the
  permanent fixes (interlocks, air-header isolation, APFC repair) by payback. Avoided CO₂ = kWh saved × factor.
  PF correction mostly cuts penalties and kVA demand; its kWh saving is small, so it is not counted as CO₂.
- **Why it matters:** India's Carbon Credit Trading Scheme has set emission-intensity targets for 490 obligated
  entities (282 notified in Oct 2025, 208 in Jan 2026). A plant that supplies them can show its electricity carbon per unit, measured.

## Sustainable Development Goals

| SDG target | How GreenGauge contributes |
|---|---|
| 7.3 Double the rate of improvement in energy efficiency | Finds and prices avoidable kWh in every shift |
| 9.4 Upgrade industries for resource efficiency and clean technology | Low-cost retrofit metering for existing plants and MSMEs |
| 12.2 Efficient use of natural resources | kWh per unit tracked and benchmarked over time |
| 13.2 Integrate climate measures | Scope 2 CO₂ per unit, avoidable CO₂, supports CCTS supply chains |
| 8.2 Productivity through technology | Cuts energy cost per unit, a direct margin gain for small plants |

India has about 6.3 crore MSMEs (BEE), over 90% of industrial units, using around a quarter of industrial energy.

## Results on real data

| | Factory A (Ireland, 2025) | Plant B (steel, Korea, 2018) |
|---|---|---|
| Data | 43 assets, 15-min, 223 days | Main meter with kVArh, 15-min, 365 days |
| Machines left running | **₹2.87 L/yr**, 36,340 kWh, 24.5 t CO₂ | (no machine meters) |
| Compressed air | Compressors at **62%** of production load with the line stopped | |
| Power factor | (not in data) | PF 0.903; below 0.90 in 7 of 12 months; **₹63,395/yr** penalty under TN rules |
| Demand | 30-min peak 561 kW vs median 248 kW | ₹3.21 L/yr saved by avoiding the 3 worst half-hours a month |
| Unusual days | | 17 flagged; all 12 low days were real holidays or shutdowns |

₹ apply the Tamil Nadu HT I-A tariff to the readings. Scripts: `tools/real_data/factory_ireland.py` and
`tools/validate_real_data.py`; outputs and charts in `validation/`.

## Telegram alerts

New problems go to the shift supervisor in English and Tamil; when a machine left running is switched off, a
follow-up reports what it cost. Create a bot with @BotFather, send it a message from the supervisor's phone,
run `python tools/telegram_chat_id.py YOUR_TOKEN`, then copy `.env.example` to `.env` and fill in
`TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` (`.env` is git-ignored). Without a token the service runs in
dry-run mode: `docker compose logs -f alerts`.

## Public demo site (Vercel)

Vercel hosts the dashboard but not the backend, so the deployed site shows a recorded moment of the running
system (`dashboard/public/demo/`). In the snapshot the units box calculates per-unit figures in the page
without saving. To record a new snapshot with the stack running: `python tools/export_demo.py`, then commit
and push (Vercel redeploys on every push; root directory `dashboard`).

## Sources

- TNERC Tariff Order No. 6 of 2025 (30 Jun 2025, effective 1 Jul 2025): HT I-A energy, demand, ToD and PF compensation.
- Tamil Nadu Electricity Supply Code reg. 5 (demand charges, as amended 2023) and reg. 7 (meters, check meters);
  TN Electricity Distribution Code s.46.
- GERC tariff schedule (w.e.f. 1 Apr 2026); KSEB HT-I(A) tariff 2025-27; MSEDCL kVAh billing (Apr 2020);
  CEA *Report on rationalising Fixed Charge* (Aug 2026).
- CEA CO₂ Baseline Database for the Indian Power Sector, v22.0 (Aug 2026).
- Bureau of Energy Efficiency: CCTS greenhouse-gas emission-intensity target notifications (Oct 2025, Jan 2026); MSME programme.
- UN SDG targets 7.3, 8.2, 9.4, 12.2, 13.2.
- Flynn et al. (2026), doi:10.5281/zenodo.19180972, CC BY 4.0. UCI Steel Industry Energy Consumption, doi:10.24432/C52G8C, CC BY 4.0.

Fix costs in `config/analytics.yaml` are indicative: use vendor quotes for a real plant.

---
Team Watt Matters (SRMIST): Jai Aaditya S, Vishwa K, Giridaran Y · Schneider Electric Yuva Yodha Energy Tech Hackathon, Track 4 (Smart Manufacturing).
