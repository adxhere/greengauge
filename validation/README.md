# GreenGauge on real industrial meter data

GreenGauge's main-meter checks were run on a full year of real readings from a working steel plant. They found a capacitor-switching fault, the half-hours that set the demand bill, and every shutdown day, without being told about any of them.

**Data:** *Steel Industry Energy Consumption*, UCI Machine Learning Repository (Sathishkumar, Shin & Cho, 2021), [DOI 10.24432/C52G8C](https://doi.org/10.24432/C52G8C), CC BY 4.0. It holds 35,040 fifteen-minute readings for 1 Jan–31 Dec 2018 from DAEWOO Steel Co. Ltd, Gwangyang, South Korea, a small plant making coils and steel plates. Total use was 959,637 kWh (about 110 kW average, about 270 kW while producing). No readings are missing.

**What it is not:** the dataset has a main meter only, with no production counts and no machine-level meters. So it tests the checks that need just a main meter: power factor, capacitors, demand, time of day, anomalies and carbon. The per-casting results come from the simulated foundry. Rupee figures apply the Tamil Nadu HT I-A tariff (`config/analytics.yaml`) to this plant's readings.

Reproduce: `python tools/validate_real_data.py Steel_industry_data.csv --out validation`

## Findings

| Check | What GreenGauge found | Under the Tamil Nadu tariff |
|---|---|---|
| Capacitors / power factor | Power factor 0.903 for the year, below 0.90 in 7 of 12 months. Yet 92% of leading (over-corrected) kVArh happens when load is under 50 kW. At weekday lunch, load is 32 kW while the capacitors push 75 kVAr. This pattern is consistent with a **fixed capacitor bank that never switches**. | ₹63,395/yr low-PF penalty. About 175 kVAr more correction needed during production, plus automatic switching (APFC) |
| Maximum demand | Peak 661 kVA. Each month's charge is set by its single worst half-hour. | Avoiding the 3 worst half-hours a month: up to ₹3.21 lakh/yr in demand charges (where billed demand is above the 90% contract floor) |
| Time of day | 36% of energy falls in the peak windows (6–10 am, 6–10 pm) | ₹6.47 lakh/yr peak surcharge exposure (not a saving: shifting depends on the production plan) |
| Anomaly detection | 17 days flagged. All 12 low days are shutdowns: 8 public holidays (New Year, Lunar New Year, Labour Day, Chuseok, Christmas) and 4 likely planned shutdowns (1–3 Aug, 31 Dec). 5 high days (18–20 Jan, 26 Jan, 24 Feb) used about twice the normal energy and would be raised for investigation. | — |
| Baseline without production data | A calendar-only baseline scores CV(RMSE) 45% on Jul–Dec, well above ASHRAE Guideline 14's limit | Confirms the design choice: GreenGauge ties energy to output, not to the calendar |
| Carbon | The dataset's own CO₂ column implies 0.421 kg CO₂/kWh (Korean grid). At India's grid factor (0.710) the same plant would emit about 681 t CO₂ a year. | — |

![Capacitors never switch off](real_capacitors.png)

![Flagged days](real_anomalies.png)

Full numbers: `real_data_results.json`.
