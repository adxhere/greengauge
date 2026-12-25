import { createContext, useContext, useState } from 'react';
import { DEMO } from './api.js';
import { num } from './format.js';

// What one "unit" is at this plant (a part, a kg, a metre...), from config/analytics.yaml
export const SiteContext = createContext({ unit_singular: 'unit', unit_plural: 'units' });
export function useSite() { return useContext(SiteContext); }

// In the demo snapshot there is no backend to save to, so entries live in the page (per period).
const DemoUnits = createContext({ get: () => null, set: () => {} });
export function DemoUnitsProvider({ children }) {
  const [byDays, setByDays] = useState({});
  const value = { get: (days) => byDays[days] ?? null, set: (days, n) => setByDays((s) => ({ ...s, [days]: n })) };
  return <DemoUnits.Provider value={value}>{children}</DemoUnits.Provider>;
}

// Totals with per-unit figures: from the API, or (demo) from what the visitor typed in.
export function useTotals(totals, days) {
  const demo = useContext(DemoUnits);
  if (!totals) return totals;
  const typed = DEMO ? demo.get(days) : null;
  if (!typed) return totals;
  return {
    ...totals, units: typed, demo_entry: true,
    kwh_per_unit: totals.kwh / typed,
    cost_per_unit_inr: totals.energy_cost_inr / typed,
    kg_co2_per_unit: totals.co2_kg / typed,
  };
}

// The supervisor's production entry. Live: saved to the database (POST /api/production).
export function ProductionEntry({ days, onSaved, compact = false }) {
  const site = useSite();
  const demo = useContext(DemoUnits);
  const [value, setValue] = useState('');
  const [state, setState] = useState({ busy: false, msg: null, error: null });

  async function submit(e) {
    e.preventDefault();
    const n = Math.round(Number(value));
    if (!Number.isFinite(n) || n <= 0) { setState({ busy: false, msg: null, error: `Enter how many ${site.unit_plural} were produced.` }); return; }
    if (DEMO) {
      demo.set(days, n);
      setState({ busy: false, msg: `Using ${num(n, 0)} ${site.unit_plural} for this period (not saved: demo snapshot).`, error: null });
      return;
    }
    setState({ busy: true, msg: null, error: null });
    try {
      const res = await fetch('/api/production', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ units: n, source: 'dashboard', note: `entered on the dashboard (${days}-day view)` }),
      });
      if (!res.ok) throw new Error((await res.json()).detail?.[0]?.msg || res.statusText);
      setValue('');
      setState({ busy: false, msg: `Saved: ${num(n, 0)} ${site.unit_plural}. Per-${site.unit_singular} figures update in a few seconds.`, error: null });
      onSaved?.();
    } catch (err) {
      setState({ busy: false, msg: null, error: `Couldn't save: ${err.message}` });
    }
  }

  return (
    <form className={`entry${compact ? ' compact' : ''}`} onSubmit={submit}>
      <label htmlFor={`units-${days}`} className="entry-label">
        {site.unit_plural.charAt(0).toUpperCase() + site.unit_plural.slice(1)} produced{DEMO ? ' in this period' : ' (shift entry)'}
        <span className="entry-tag">ENTERED BY SUPERVISOR</span>
      </label>
      <div className="entry-row">
        <input id={`units-${days}`} type="number" inputMode="numeric" min="1" step="1" placeholder="e.g. 1200"
          value={value} onChange={(e) => setValue(e.target.value)} />
        <button type="submit" className="btn solid" disabled={state.busy}>{state.busy ? 'Saving…' : DEMO ? 'Calculate' : 'Save'}</button>
      </div>
      {state.msg && <div className="entry-msg">{state.msg}</div>}
      {state.error && <div className="entry-msg alarm">{state.error}</div>}
    </form>
  );
}
