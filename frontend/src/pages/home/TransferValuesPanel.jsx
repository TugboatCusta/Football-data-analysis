import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { estimate, euros, mixedSignal, roundEstimate } from "../../helpers/api.js";
import { onLink, playerUrl } from "../../helpers/nav.js";
import { dayMonthYear } from "../../helpers/time.js";
import { useSlideTo } from "../../helpers/useSlideTo.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import ValueCard from "../player/ValueCard.jsx";
import ValueInfo from "./ValueInfo.jsx";

// "+20%" / "−7%" / "level", from the rounded forecast so it agrees with the figure beside it
const change = (forecast, price) => {
  const pct = Math.round(100 * (roundEstimate(forecast) / price - 1));
  return pct === 0 ? "level" : `${pct > 0 ? "+" : "−"}${Math.abs(pct)}%`;
};

const SHOWN = 5, STARS_SHOWN = 3;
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

// the date most listed prices share: said once above the lists, so a row only shows a date that differs
function commonDate(players) {
  const n = {};
  for (const { price_date: d } of players) if (d) n[d] = (n[d] ?? 0) + 1;
  return Object.keys(n).sort((a, b) => n[b] - n[a] || b.localeCompare(a))[0];
}

// swap is "" on first load, "swap" for a filter switch, "next" / "prev" for a page turn; start numbers the ranks
function Rows({ players, pricesFrom, detail, under, onOpen, swap = "", start = 0 }) {
  return (
    <ol className={swap ? `vals vals-swap vals-${swap}` : "vals"}>
      {players.map((p, i) => (
        <li key={p.id}>
          <button type="button" className="val val-btn" onClick={() => onOpen(p)} aria-haspopup="dialog">
            <span className="rank">{start + i + 1}</span>
            <span className="val-crest" aria-hidden="true"><ClubBadge team={p.club} /></span>
            <span className="who">
              <b>{p.name}</b>
              <span className="val-club">{p.club} · {p.age != null ? Math.floor(p.age) : "—"}{p.minutes < 900 && ` · Only ${p.minutes} mins`}</span>
              {p.price_date && p.price_date !== pricesFrom && <span className="val-club">Price from {dayMonthYear(p.price_date)}</span>}
              {under?.(p)}
            </span>
            {detail(p)}
          </button>
        </li>
      ))}
    </ol>
  );
}

// keeps a paged list as tall as its tallest page so far, so the arrows below don't jump up under the pointer on a
// short last page; starts over when reset changes (a new filter) or the window is resized
function useSteadyHeight(reset) {
  const box = useRef(null), tallest = useRef(0);
  useLayoutEffect(() => {
    const clear = () => { tallest.current = 0; if (box.current) box.current.style.minHeight = ""; };
    clear();
    addEventListener("resize", clear);
    return () => removeEventListener("resize", clear);
  }, [reset]);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.minHeight = "";
    tallest.current = Math.max(tallest.current, el.offsetHeight);
    el.style.minHeight = `${tallest.current}px`;
  });
  return box;
}

// "6–10 of 28" with arrows; hidden when everything fits on one page. aria-disabled keeps focus on the arrow at
// either end, where a disabled button would drop it.
function Pager({ page, size, total, label, onPage }) {
  const pages = Math.ceil(total / size);
  if (pages <= 1) return null;
  const turn = (to, dir) => { if (to >= 0 && to < pages) onPage(to, dir); };
  return (
    <div className="val-pager" role="group" aria-label={`${label} pages`}>
      <span className="val-pager-n" aria-live="polite">{page * size + 1}–{Math.min(total, (page + 1) * size)} of {total}</span>
      <button type="button" aria-label="Previous page" aria-disabled={page === 0} onClick={() => turn(page - 1, "prev")}><ChevronLeft size={18} aria-hidden="true" /></button>
      <button type="button" aria-label="Next page" aria-disabled={page === pages - 1} onClick={() => turn(page + 1, "next")}><ChevronRight size={18} aria-hidden="true" /></button>
    </div>
  );
}

// the market price on the right; what the label rests on, and the next price, run under the name
const price = p => <span className="eur"><b>{euros(p.price_eur)}</b><small>price</small>{mixedSignal(p) && <span className="val-tag">Mixed signal</span>}</span>;
// "€23–67m"; keeps both units when they differ, as in "€400k–€1.2m"
const range = (low, high) => {
  const [a, b] = [estimate(low), estimate(high)];
  return a.at(-1) === b.at(-1) ? `${a.slice(0, -1)}–${b.slice(1)}` : `${a}–${b}`;
};
const reason = p => (
  <span className="val-why">
    <span>Plays like <b className={p.performance_label === "above" ? "up" : "down"}>{range(p.performance_low_eur, p.performance_high_eur)}</b></span>
    <small>Next price likely {estimate(p.forecast_eur)}</small>
  </span>
);

const forecast = p => (
  <span className="eur">{euros(p.price_eur)}<small className="up">Next {estimate(p.forecast_eur)} · {change(p.forecast_eur, p.price_eur)}</small></span>
);

// Undervalued and overvalued players (gated labels) with the performance range behind the label, and the rising stars.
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
  // the lists animate only on a switch or page turn, not on first load (the column already rises in)
  const [move, setMove] = useState({ labelled: "", stars: "" });
  const [page, setPage] = useState({ labelled: 0, stars: 0 });
  const all = values[filter] ?? [];
  const pricesFrom = commonDate([...(values.undervalued ?? []), ...(values.overvalued ?? []), ...values.rising_stars]);
  const labelled = all.slice(page.labelled * SHOWN, (page.labelled + 1) * SHOWN);
  const stars = values.rising_stars.slice(page.stars * STARS_SHOWN, (page.stars + 1) * STARS_SHOWN);
  const labelledBox = useSteadyHeight(filter), starsBox = useSteadyHeight(null);
  const turn = list => (to, dir) => { setPage(p => ({ ...p, [list]: to })); setMove(m => ({ ...m, [list]: dir })); };

  return (
    <section className="panel" aria-labelledby="tv-h">
      <div className="panel-h"><h2 id="tv-h">Transfer value</h2><ValueInfo asOf={values.as_of} /></div>
      {pricesFrom && <p className="val-date">Transfermarkt prices from {dayMonthYear(pricesFrom)}</p>}
      <Filter value={filter} onPick={k => { setFilter(k); setPage(p => ({ ...p, labelled: 0 })); setMove(m => ({ ...m, labelled: "swap" })); }} />
      <div className="val-page" ref={labelledBox}>
        {labelled.length
          ? <Rows key={`${filter}-${page.labelled}`} swap={move.labelled} start={page.labelled * SHOWN} players={labelled} pricesFrom={pricesFrom} detail={price} under={reason} onOpen={setOpen} />
          : <p className="val-none">No player stands out right now.</p>}
      </div>
      <Pager page={page.labelled} size={SHOWN} total={all.length} label={filter === "undervalued" ? "Undervalued" : "Overvalued"} onPage={turn("labelled")} />
      <div className="val-sub">
        <h3>Rising stars</h3>
        <p>23 or under with 900+ minutes, forecast to rise at Transfermarkt’s next update.</p>
      </div>
      <div className="val-page" ref={starsBox}>
        {stars.length
          ? <Rows key={page.stars} swap={move.stars} start={page.stars * STARS_SHOWN} players={stars} pricesFrom={pricesFrom} detail={forecast} onOpen={setOpen} />
          : <p className="val-none">No young player qualifies right now.</p>}
      </div>
      <Pager page={page.stars} size={STARS_SHOWN} total={values.rising_stars.length} label="Rising stars" onPage={turn("stars")} />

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
