import { usePoll } from '../api.js';
import { BarChart } from '../components/charts.jsx';
import { GaugeMark } from '../components/Sidebar.jsx';
import { ErrorStrip, Skeleton } from '../components/ui.jsx';
import { dateRange, dayLabel, num } from '../format.js';
import { DEMO } from '../api.js';
import { ProductionEntry, useSite, useTotals } from '../units.jsx';

function isoWeek(iso) {
  const d = new Date(iso);
  const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
  const day = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - day);
  const yearStart = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
  return { year: t.getUTCFullYear(), week: Math.ceil(((t - yearStart) / 86400000 + 1) / 7) };
}

export default function Certificate({ days }) {
  const site = useSite();
  const carbon = usePoll(`/api/carbon?days=${days}`, 60000);
  const raw = carbon.data;
  const t = useTotals(raw ? { kwh: raw.electricity_kwh, units: raw.units, co2_kg: raw.total_co2_kg, energy_cost_inr: 0,
    kg_co2_per_unit: raw.kg_co2_per_unit } : null, days);
  if (!raw) return <Skeleton h={600} />;
  const c = { ...raw, units: t.units, kg_co2_per_unit: t.kg_co2_per_unit };
  const U = site.unit_singular, Us = site.unit_plural;

  const initials = (c.plant || 'Plant').split(/\s+/).map((w) => w[0]).join('').toUpperCase();
  const { year, week } = isoWeek(c.period.end);
  const certId = `GG-${initials}-${year}-W${String(week).padStart(2, '0')}`;
  const red = c.reduction || {};
  const avoidT = red.avoidable_co2_t_per_year || 0;
  const avoidedInPeriod = avoidT * 1000 * (c.period.days / 365);
  const perUnitAfter = c.units ? (c.total_co2_kg - avoidedInPeriod) / c.units : null;
  const daily = c.daily.slice(-7);
  const showDaily = !t.demo_entry && daily.filter((d) => d.kg_co2_per_unit !== null).length >= Math.max(3, Math.ceil(daily.length / 2));
  const worst = daily.filter((d) => d.kg_co2_per_unit !== null).reduce((a, d) => (!a || d.kg_co2_per_unit > a.kg_co2_per_unit ? d : a), null);
  const hasUnits = !!c.units;

  return (
    <div className="cert-wrap">
      <ErrorStrip error={carbon.error} />
      <div className="no-print" style={{ alignSelf: 'stretch', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
        <div>
          <div className="kicker">Carbon certificate</div>
          <h1 className="page-title">A statement buyers can use.</h1>
        </div>
        <button type="button" className="btn solid" onClick={() => window.print()}>Print or save as PDF</button>
      </div>
      {!hasUnits && (
        <div className="card no-print" style={{ alignSelf: 'stretch' }}>
          <div className="card-sub">Carbon per {U} needs the number of {Us} made in this period. GreenGauge never assumes it.</div>
          <ProductionEntry days={days} />
        </div>
      )}

      <article className="cert" aria-label="Product carbon statement">
        <div className="cert-band">
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <GaugeMark size={30} />
            <span className="brand-name" style={{ fontSize: 17 }}>Green<span>Gauge</span></span>
          </div>
          <div className="mono" style={{ textAlign: 'right', fontSize: 11, letterSpacing: 1, lineHeight: 1.6 }}>
            <div className="green">PRODUCT CARBON STATEMENT</div>
            <div className="muted">NO. {certId}</div>
          </div>
        </div>
        <div className="cert-body">
          <div>
            <div className="kick">{c.product} · {dateRange(c.period.start, c.period.end)}</div>
            {hasUnits
              ? <h1>{num(c.kg_co2_per_unit, 2)} kg CO₂<br /><span>per {U}</span></h1>
              : <h1>{num(c.total_co2_kg / 1000, 2)} t CO₂<br /><span>in this period</span></h1>}
            <p className="lead">Electricity-related emissions at {c.plant} ({c.location}), measured at the plant's main meter.</p>
          </div>
          <div className="cert-table">
            <div><span>Reporting period</span><span>{dateRange(c.period.start, c.period.end)} ({num(c.period.days, 1)} days)</span></div>
            <div><span>{Us.charAt(0).toUpperCase() + Us.slice(1)} produced</span><span>{hasUnits ? `${c.units.toLocaleString('en-IN')} (entered by supervisor${t.demo_entry ? ', demo' : ''})` : 'not entered yet'}</span></div>
            <div><span>Electricity consumed</span><span>{num(c.electricity_kwh, 1)} kWh</span></div>
            <div><span>Grid emission factor</span><span>{c.emission_factor_kg_per_kwh} kg CO₂/kWh <span className="placeholder">({c.emission_factor_source || 'CEA CO₂ Baseline Database'})</span></span></div>
            <div><span>Total emissions</span><span>{num(c.total_co2_kg / 1000, 2)} t CO₂</span></div>
            <div><span>Scope</span><span>{c.scope}</span></div>
          </div>
          {showDaily && daily.length > 1 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              <div className="mono" style={{ fontSize: 11, letterSpacing: 1.4, color: '#4E6154' }}>KG CO₂ PER {U.toUpperCase()}, DAILY</div>
              <BarChart light data={daily.map((d) => ({ label: dayLabel(d.date), value: d.kg_co2_per_unit, highlight: worst && d.date === worst.date }))}
                ariaLabel={`Daily kg CO2 per ${U}: ${daily.map((d) => d.kg_co2_per_unit ?? 'no count').join(', ')}`} />
            </div>
          )}
          {avoidT > 0 && (
            <div className="cert-callout">
              <div className="v">−{num(avoidT, 1)} t</div>
              <p>CO₂ a year ({num(red.avoidable_pct, 1)}% of this plant's electricity emissions) can be avoided with the fixes GreenGauge found: machines and compressors left running with no production.{hasUnits && perUnitAfter ? <> That brings each {U} down to about <b>{num(perUnitAfter, 2)} kg</b>.</> : null}</p>
            </div>
          )}
          <p className="method"><b>Method.</b> CO₂ (kg) = electricity used (kWh) × grid emission factor (kg CO₂/kWh); per {U} = CO₂ ÷ {Us} produced in the same period. Electricity is metered at the main incomer; {Us} are entered by the shift supervisor. Avoidable CO₂ = kWh the fixes save × the same factor. Covers purchased electricity only (Scope 2, location-based); fuels, materials and transport are not included.</p>
          <div className="cert-sign">
            <div><div className="line">[AUTHORISED SIGNATORY]</div><div className="who">{c.plant}</div></div>
            <div><div className="line">Issued [DATE]</div><div className="who">Generated by GreenGauge</div></div>
          </div>
        </div>
        <div className="cert-foot"><span>DEMONSTRATION STATEMENT · REAL METER DATA (OPEN DATASET){DEMO ? ' · SNAPSHOT' : ''}</span><span>PAGE 1 OF 1</span></div>
      </article>
    </div>
  );
}
