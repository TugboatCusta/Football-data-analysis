import { useEffect, useRef, useState } from "react";
import { estimate, euros, roundEstimate } from "../../helpers/api.js";
import { onLink, playerUrl } from "../../helpers/nav.js";
import { useSlideTo } from "../../helpers/useSlideTo.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import ValueCard from "../player/ValueCard.jsx";
import ValueInfo from "./ValueInfo.jsx";

// "+20%" / "−7%" / "level", from the rounded forecast so it agrees with the figure beside it
const change = (forecast, price) => {
  const pct = Math.round(100 * (roundEstimate(forecast) / price - 1));
  return pct === 0 ? "level" : `${pct > 0 ? "+" : "−"}${Math.abs(pct)}%`;
};

const LABEL = { above: "Undervalued", below: "Overvalued" };

// the biggest gap between model value and price first
const byGap = p => Math.abs(Math.log(p.performance_eur / p.price_eur));
const SHOWN = 5;
const FILTERS = [["undervalued", "Undervalued"], ["overvalued", "Overvalued"]];

function Filter({ value, onPick }) {
  const [box, on] = useSlideTo(value);
  return (
    <div className="pl-toggle val-filter" role="group" aria-label="Show" ref={box}>
      {FILTERS.map(([k, label]) => <button key={k} type="button" aria-pressed={k === value} onClick={() => onPick(k)}>{label}</button>)}
      <div className="pl-toggle-on" ref={on} aria-hidden="true">{FILTERS.map(([k, label]) => <span key={k} className={`val-on-${k}`}>{label}</span>)}</div>
    </div>
  );
}

function Rows({ players, detail, onOpen, swap }) {
  return (
    <ol className={swap ? "vals vals-swap" : "vals"}>
      {players.map((p, i) => (
        <li key={p.id}>
          <button type="button" className="val val-btn" onClick={() => onOpen(p)} aria-haspopup="dialog">
            <span className="rank">{i + 1}</span>
            <span className="val-crest" aria-hidden="true"><ClubBadge team={p.club} /></span>
            <span className="who">
              <b>{p.name}</b>
              <span className="val-club">{p.club} · {p.age != null ? Math.floor(p.age) : "—"}</span>
            </span>
            {detail(p)}
          </button>
        </li>
      ))}
    </ol>
  );
}

// Transfermarkt price → model value, with the label
const compare = p => (
  <span className="eur">
    <span className={`val-tag ${p.performance_label === "above" ? "up" : "down"}`}>{LABEL[p.performance_label]}</span>
    <span className="val-pair">{euros(p.price_eur)} <span aria-label="to">→</span> <b>{estimate(p.performance_eur)}</b></span>
  </span>
);

const forecast = p => (
  <span className="eur">{euros(p.price_eur)}<small className="up">Next {estimate(p.forecast_eur)} · {change(p.forecast_eur, p.price_eur)}</small></span>
);

// Transfermarkt prices against the model's value from this season's football (gated labels), and the rising stars.
// A row opens a popup with the player's full value outlook. values is the /values response.
export default function TransferValuesPanel({ values }) {
  const dialog = useRef(null);
  const [open, setOpen] = useState(null);
  // open after the card has rendered, so the modal's focus lands on its Close button
  useEffect(() => {
    if (!open || dialog.current.open) return;
    dialog.current.showModal();
    dialog.current.querySelector(".vdlg-close")?.focus();
  }, [open]);
  const [filter, setFilter] = useState("undervalued");
  // the list animates only on a switch, not on first load (the column already rises in)
  const [switched, setSwitched] = useState(false);
  const labelled = [...(values[filter] ?? [])].sort((a, b) => byGap(b) - byGap(a)).slice(0, SHOWN);

  return (
    <section className="panel" aria-labelledby="tv-h">
      <div className="panel-h"><h2 id="tv-h">Transfer value</h2><ValueInfo asOf={values.as_of} /></div>
      <Filter value={filter} onPick={k => { setFilter(k); setSwitched(true); }} />
      {labelled.length ? <Rows key={filter} swap={switched} players={labelled} detail={compare} onOpen={setOpen} /> : <p className="val-none">No player stands out right now.</p>}
      <div className="val-sub">
        <h3>Rising stars</h3>
        <p>23 or under with 900+ minutes, forecast to rise at Transfermarkt's next update.</p>
      </div>
      {values.rising_stars.length
        ? <Rows players={values.rising_stars} detail={forecast} onOpen={setOpen} />
        : <p className="val-none">No young player qualifies right now.</p>}

      {/* native modal: focus is trapped and Escape closes it; a click on the backdrop closes it too */}
      <dialog ref={dialog} className="vdlg" aria-labelledby="vdlg-h" onClose={() => setOpen(null)}
        onClick={e => { if (e.target === e.currentTarget) dialog.current.close(); }}>
        {open && (
          <ValueCard v={{ ...open, accuracy: values.accuracy ?? [] }} heading={open.name} headingId="vdlg-h"
            actions={
              <div className="vdlg-actions">
                <a className="vdlg-profile" href={`${playerUrl(open.id)}#value-breakdown`} onClick={e => { dialog.current.close(); onLink(e); }}>Open profile</a>
                <button type="button" className="vdlg-close" onClick={() => dialog.current.close()}>Close</button>
              </div>
            } />
        )}
      </dialog>
    </section>
  );
}
