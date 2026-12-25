import ev from '../evidence.json';
import { money, num } from '../format.js';

const F = ev.factory, S = ev.steel;

export default function Evidence() {
  const lr = F.left_running, cap = S.capacitors;
  return (
    <>
      <header className="page-head">
        <div>
          <div className="kicker">Two real factories · open datasets · full years of meter data</div>
          <h1 className="page-title">Tested on real meters.</h1>
        </div>
      </header>
      <div className="note-strip">
        GreenGauge began with small foundries and was built for <b>any factory</b>. Every number on this page comes from
        real, published meter data. Rupees apply the <b>Tamil Nadu HT I-A tariff</b> (₹7.50/kWh, time-of-day rates, PF rules of
        TNERC Tariff Order 6 of 2025) to those readings; CO₂ uses India's grid factor, <b>0.675 kg/kWh</b> (CEA v22.0, FY 2025-26).
      </div>

      <section className="grid cols-4" aria-label="Headline results">
        <div className="card hero-green">
          <div className="label">Left running, per year</div>
          <div className="big" style={{ fontWeight: 800 }}>{money(lr.avoidable_inr_per_year)}</div>
          <div className="sub">{num(lr.avoidable_kwh_per_year, 0)} kWh · factory A</div>
        </div>
        <div className="card">
          <div className="label">CO₂ avoidable</div>
          <div className="big">{num(lr.avoidable_co2_t_per_year, 1)}<small> t/yr</small></div>
          <div className="sub">{num(lr.avoidable_share_of_grid_import_pct, 1)}% of the site's electricity, with no capex beyond timers</div>
        </div>
        <div className="card warn">
          <div className="label amber">Air made for nothing</div>
          <div className="big amber">{num(F.compressors.stopped_load_as_share_of_producing_pct, 0)}%</div>
          <div className="sub">compressor load with the line stopped, vs producing · factory A</div>
        </div>
        <div className="card">
          <div className="label">PF penalty under TN rules</div>
          <div className="big">{money(cap.pf_penalty_under_tn_tariff_inr_per_year)}<small>/yr</small></div>
          <div className="sub">PF {cap.annual_pf} · below 0.90 in {cap.months_below_0_90} of 12 months · plant B</div>
        </div>
      </section>

      <section className="grid wide-left">
        <div className="card">
          <div className="card-head">
            <div>
              <h2 className="card-title">Factory A: the compressors keep running when production stops</h2>
              <div className="card-sub">{F.facility} · {F.window}</div>
            </div>
          </div>
          <img className="ev-img" src="/evidence/real_factory_week.png" alt="One week of the real factory's grid import and its two compressors. When the presses stop on Saturday night the factory still draws about 100 kW and the compressors keep running." />
          <p className="card-note">{F.compressors.finding}</p>
          <p className="src">Source: {F.source}.</p>
        </div>
        <div className="card">
          <h2 className="card-title">What factory A looks like</h2>
          <div className="kv">
            <span>Grid electricity, per year</span><span>{num(F.profile.grid_import_kwh_per_year / 1e6, 2)} GWh</span>
            <span>Average load</span><span>{num(F.profile.average_kw, 0)} kW</span>
            <span>Load when producing (median)</span><span>{num(F.profile.plant_load_when_producing_median_kw, 0)} kW</span>
            <span>Load when stopped (median)</span><span>{num(F.profile.plant_load_when_stopped_median_kw, 0)} kW</span>
            <span>Time in sustained stops</span><span>{num(F.profile.share_of_time_in_sustained_stops_pct, 1)}%</span>
            <span>30-min peak / median</span><span>{num(F.demand.annual_peak_kw_30min, 0)} / {num(F.demand.median_kw_30min, 0)} kW</span>
          </div>
          <p className="card-note small">{F.profile.schedule_seen}</p>
          <img className="ev-img" src="/evidence/real_factory_left_running.png" alt="Machines left running while production was stopped, in rupees per year: the first compressor and two presses lead." />
        </div>
      </section>

      <section className="grid wide-left">
        <div className="card">
          <div className="card-head">
            <div>
              <h2 className="card-title">Plant B: the capacitors never switch</h2>
              <div className="card-sub">{S.period} · main meter with kVArh, every 15 minutes</div>
            </div>
          </div>
          <img className="ev-img" src="/evidence/real_capacitors.png" alt="Weekday average load and leading kVAr at a real steel plant: at lunch and after the shift the load drops but the capacitors keep pushing about 75 kVAr." />
          <p className="card-note">{cap.finding}</p>
          <p className="src">Source: {S.source}.</p>
        </div>
        <div className="card">
          <h2 className="card-title">What GreenGauge found at plant B</h2>
          <div className="kv">
            <span>Electricity, per year</span><span>{num(S.profile.annual_kwh, 0)} kWh</span>
            <span>Annual power factor</span><span>{cap.annual_pf}</span>
            <span>PF penalty (TN rules)</span><span>{money(cap.pf_penalty_under_tn_tariff_inr_per_year)}/yr</span>
            <span>Capacitors to add for PF 0.98</span><span>{cap.extra_kvar_needed_in_production_to_reach_0_98_p95} kVAr</span>
            <span>Demand charge saved (3 worst half-hours/month avoided)</span><span>{money(S.max_demand.saving)}/yr</span>
            <span>Energy in TN peak hours</span><span>{num(S.time_of_day.share_of_kwh_in_tn_peak_windows_pct, 0)}%</span>
            <span>Unusual days flagged</span><span>{S.anomalies.days_flagged}</span>
            <span>Low days that were real holidays or shutdowns</span><span>{S.anomalies.low_days_matching_holidays_or_shutdowns} of {S.anomalies.low_days}</span>
          </div>
          <p className="card-note small">{S.max_demand.finding}</p>
        </div>
      </section>

      <section className="card">
        <h2 className="card-title">How the numbers were worked out</h2>
        <ul className="card-note" style={{ margin: 0, paddingLeft: 18, display: 'flex', flexDirection: 'column', gap: 4 }}>
          {F.assumptions.map((a) => <li key={a}>{a}</li>)}
          <li>Power factor = kWh ÷ kVAh for each month; penalty per TNERC T.O. 6 of 2025 (1% per 0.01 for 0.89–0.85; 1.5% per 0.01 from 0.90 for 0.84–0.75; 2% per 0.01 from 0.90 below 0.75) on that month's energy charges.</li>
          <li>Factory A's data has no power factor (kW only), so no PF figure is claimed for it. Plant B has no machine meters, so no machine-level figure is claimed for it.</li>
          <li>Neither dataset includes production counts. On the live dashboard, units come only from the supervisor's entries.</li>
        </ul>
        <p className="src">Code and full results: <a href="https://github.com/adxhere/greengauge/tree/main/validation">github.com/adxhere/greengauge/validation</a></p>
      </section>
    </>
  );
}
