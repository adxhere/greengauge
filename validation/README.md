# GreenGauge on real industrial meter data

GreenGauge's checks were run on two published, real industrial datasets, a full year each. No numbers here are
simulated. Rupee figures apply the **Tamil Nadu HT I-A tariff** (TNERC Tariff Order No. 6 of 2025: ₹7.50/kWh,
time-of-day rates, PF compensation bands, ₹608/kVA/month) to each plant's readings. CO₂ uses India's grid factor,
**0.675 kg CO₂/kWh** (CEA CO₂ Baseline Database v22.0, FY 2025-26).

## Factory A: machine-level meters (Ireland, 2025)

**Data:** Flynn, Murphy, Walsh & Riordan (2026), *Data* 11(5):101, doi:10.3390/data11050101; dataset
[doi:10.5281/zenodo.19180972](https://doi.org/10.5281/zenodo.19180972), CC BY 4.0. A medium-scale manufacturing
site (~150 staff), 43 metered assets (presses, compressors, mixers, extraction, air handling, utilities, grid
import), 15-minute energy per asset and phase. Analysed: 23 May–31 Dec 2025 (223 days, windows the dataset marks
reliable), scaled to a year. The data has kW only (no kVAr), so **no power-factor claim is made for this site**.

Reproduce: `python tools/real_data/factory_ireland.py path/to/dataset --out validation`

| Check | Result |
|---|---|
| Profile | 2.03 GWh/yr from the grid; 232 kW average; 268 kW median producing, 88 kW median with the line stopped; sustained stops 12.4% of the time |
| Machines left running | Compressors, presses, extraction fans and mixers running during stops of 2 h or more (after a 30-minute grace): **36,340 kWh/yr = ₹2.87 lakh/yr = 24.5 t CO₂/yr**, 1.8% of the site's electricity |
| Biggest items | Compressor A ₹70,319/yr; press I idling ₹60,738/yr; press drive E ₹34,135/yr; compressor B ₹26,799/yr |
| Compressed air | With the presses stopped, the two compressors still draw 18.2 kW, **62%** of their 29.2 kW production-time load: air leaking or used by tools left on, or compressors that should be off (12,340 kWh/yr) |
| Demand | 30-minute peak 561 kW vs median 248 kW (ratio 2.27). Not priced: Tamil Nadu bills demand per kVA and this data has no kVA |
| Phase-load imbalance | Most motors 8–12%; one press 18% median. Used as a watch flag only (15-minute per-phase kW, not currents) |

Assumptions: "producing" = presses' combined load above 40 kW; ventilation, heating, lighting and similar loads
are shown in the results file but **not** counted as avoidable.

![A week at factory A](real_factory_week.png)

![Left running, by machine](real_factory_left_running.png)

Full numbers: `real_factory_results.json`.

## Plant B: main meter with reactive power (steel, South Korea, 2018)

**Data:** *Steel Industry Energy Consumption*, UCI Machine Learning Repository (Sathishkumar, Shin & Cho, 2021),
[DOI 10.24432/C52G8C](https://doi.org/10.24432/C52G8C), CC BY 4.0. 35,040 fifteen-minute readings, 1 Jan–31 Dec
2018, DAEWOO Steel Co. Ltd, Gwangyang: kWh, lagging and leading kVArh, CO₂. 959,637 kWh in the year. No
missing readings. Main meter only, so no machine-level claim is made for this site.

Reproduce: `python tools/validate_real_data.py Steel_industry_data.csv --out validation`

| Check | Result | Under the Tamil Nadu tariff |
|---|---|---|
| Power factor | 0.903 for the year (kWh ÷ kVAh), below 0.90 in 7 of 12 months (lowest 0.863 in October). 92% of leading kVArh happens when load is under 50 kW; at weekday lunch, load is 32 kW while the capacitors push 75 kVAr: consistent with a **fixed capacitor bank that never switches** | **₹63,395/yr** PF compensation; about 175 kVAr more correction needed in production, with automatic switching (APFC) |
| Maximum demand | Peak 661 kVA; each month's charge is set by its single worst half-hour | Avoiding the 3 worst half-hours a month: up to **₹3.21 lakh/yr**, where billed demand is above the minimum billing demand |
| Time of day | 36% of energy in the TN peak windows (6–10 am, 6–10 pm) | ₹6.47 lakh/yr surcharge exposure (not a saving: shifting depends on the production plan) |
| Unusual days | 17 flagged; all 12 low days were shutdowns (8 public holidays, 4 likely planned shutdowns); 5 high days used about twice the normal energy | — |
| Baseline without production data | A calendar-only baseline scores CV(RMSE) 45% on Jul–Dec, above the ASHRAE Guideline 14 limit | Why GreenGauge ties energy to units produced |
| Carbon | The dataset's CO₂ column implies 0.421 kg/kWh (Korean grid). At India's 0.675 the same plant would emit about 648 t CO₂ a year | — |

![Capacitors never switch off](real_capacitors.png)

![Flagged days](real_anomalies.png)

Full numbers: `real_data_results.json`.
