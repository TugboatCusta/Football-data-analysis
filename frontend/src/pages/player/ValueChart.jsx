import { useEffect, useRef, useState } from "react";
import { estimate, euros } from "../../helpers/api.js";
import { monthYear } from "../../helpers/time.js";
import { useSlideTo } from "../../helpers/useSlideTo.js";

const H = 210, PAD = { t: 14, r: 16, b: 26, l: 52 };
const DAY = 864e5, GAP = 300 * DAY;
const t = d => new Date(d + "T00:00:00Z").getTime();
const iso = ms => new Date(ms).toISOString().slice(0, 10);
const MONTH = new Intl.DateTimeFormat("en-GB", { month: "short", timeZone: "UTC" });
const RANGES = [["recent", "Last 2 seasons"], ["all", "All"]];

function RangeToggle({ value, onPick }) {
  const [box, on] = useSlideTo(value);
  return (
    <div className="pl-toggle vc-range" role="group" aria-label="Show market value for" ref={box}>
      {RANGES.map(([k, label]) => <button key={k} type="button" aria-pressed={k === value} onClick={() => onPick(k)}>{label}</button>)}
      <div className="pl-toggle-on" ref={on} aria-hidden="true">{RANGES.map(([k, label]) => <span key={k}>{label}</span>)}</div>
    </div>
  );
}

// a past estimate with no other within GAP is a one-off (a few early minutes before he left the league); the latest
// estimate always stays, as it is the one the value card shows
const dropLone = model => model.filter((v, i) => i === model.length - 1
  || (i > 0 && t(v.date) - t(model[i - 1].date) < GAP)
  || t(model[i + 1].date) - t(v.date) < GAP);

// 0 to a round number above the highest value, in 3-5 steps
function yTicks(max) {
  const raw = max / 4, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw);
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

// the latest point of a series on or before a date (values are sorted by date)
const asOf = (series, date) => series.findLast(v => v.date <= date);

// Transfermarkt value over time as a step line: a valuation holds until the next one. model is the model's
// performance value at past forecast dates (held-out) and today, drawn dashed. The chosen season is shaded;
// hover or arrow keys pick a date and show both values on it. Opens on the last two seasons; All shows the whole career.
export default function ValueChart({ values: allValues, season, model: allModel = [] }) {
  const box = useRef(null);
  const [w, setW] = useState(0);
  const [hl, setHl] = useState(null);
  const [range, setRange] = useState("recent");

  // with no valuations the chart box is never drawn, so there is nothing to measure
  const drawn = allValues.length > 0;
  useEffect(() => {
    if (!drawn || !box.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, [drawn]);

  const hasValues = allValues.length > 0;
  if (!hasValues) return <p className="mx-muted">Transfermarkt has no market value on record for him.</p>;

  const lastDate = [allValues.at(-1).date, allModel.at(-1)?.date].filter(Boolean).sort().at(-1);
  // from 1 July of last season: a full season of forecasts to check plus this one (seasons run July to June)
  const latestSeason = Number(lastDate.slice(0, 4)) - (Number(lastDate.slice(5, 7)) < 7 ? 1 : 0);
  const from = `${latestSeason - 1}-07-01`;
  const longer = allValues[0].date < from || allModel.some(v => v.date < from);
  const recent = range === "recent" && longer;
  // the value in force on the first day carries the step line in from the left edge
  const held = recent && asOf(allValues, from);
  const values = recent ? [...(held ? [{ ...held, date: from }] : []), ...allValues.filter(v => v.date > from)] : allValues;
  const model = dropLone(allModel).filter(v => !recent || v.date >= from);

  const x0 = recent ? t(from) : t(values[0].date), x1 = Math.max(t(lastDate), x0 + DAY * 180);
  const ticks = yTicks(Math.max(...values.map(v => v.value_eur), ...model.map(v => v.value_eur)));
  const yMax = ticks.at(-1);
  const iw = Math.max(w - PAD.l - PAD.r, 1), ih = H - PAD.t - PAD.b;
  const X = d => PAD.l + ((t(d) - x0) / (x1 - x0)) * iw;
  const Y = v => PAD.t + ih - (v / yMax) * ih;

  const pts = values.map(v => [X(v.date), Y(v.value_eur)]);
  const line = pts.map(([x, y], i) => (i ? `H${x}V${y}` : `M${x},${y}`)).join("");
  // the model line breaks where there's more than a season between estimates (gaps stay gaps)
  const mpts = model.map(v => [X(v.date), Y(v.value_eur)]);
  const mline = mpts.map(([x, y], i) => (i && t(model[i].date) - t(model[i - 1].date) < 864e5 * 300 ? `L${x},${y}` : `M${x},${y}`)).join("");
  // every date either series has, so hover can stop on both
  const stops = [...new Set([...values, ...model].map(v => v.date))].sort();
  const spts = stops.map(d => X(d));
  const area = `${line}V${PAD.t + ih}H${pts[0][0]}Z`;

  // a label every year, or every few years on a long career; under two years, every quarter (January shows the year)
  const axis = [];
  if (x1 - x0 < 730 * DAY) {
    for (const d = new Date(x0); d.getTime() <= x1; d.setUTCMonth(d.getUTCMonth() + 1, 1)) {
      if (d.getUTCMonth() % 3 === 0 && d.getUTCDate() === 1) axis.push([iso(d.getTime()), d.getUTCMonth() ? MONTH.format(d) : d.getUTCFullYear()]);
      d.setUTCDate(1);
    }
  } else {
    const y0 = new Date(x0).getUTCFullYear() + 1, y1 = new Date(x1).getUTCFullYear();
    const every = Math.max(1, Math.ceil((y1 - y0 + 1) / Math.max(1, Math.floor(iw / 64))));
    for (let y = y0; y <= y1; y += every) axis.push([`${y}-01-01`, y]);
  }

  // the chosen season runs July to June
  const sy = Number(season.slice(0, 4));
  const bandA = Math.max(PAD.l, X(`${sy}-07-01`)), bandB = Math.min(PAD.l + iw, X(`${sy + 1}-06-30`));

  const nearest = px => spts.reduce((best, x, i) => (Math.abs(x - px) < Math.abs(spts[best] - px) ? i : best), 0);
  const onMove = e => setHl(nearest(e.clientX - box.current.getBoundingClientRect().left));
  const onKey = e => {
    const i = hl ?? stops.length - 1;
    if (e.key === "ArrowLeft") { setHl(Math.max(0, i - 1)); e.preventDefault(); }
    if (e.key === "ArrowRight") { setHl(Math.min(stops.length - 1, i + 1)); e.preventDefault(); }
    if (e.key === "Home") { setHl(0); e.preventDefault(); }
    if (e.key === "End") { setHl(stops.length - 1); e.preventDefault(); }
    if (e.key === "Escape") setHl(null);
  };
  const peak = values.reduce((a, b) => (b.value_eur > a.value_eur ? b : a));
  const last = values.at(-1);
  const at = hl != null ? stops[hl] : null;
  const tm = at && asOf(values, at);
  // a model estimate only counts on its own date or within a window after it (about one forecast window)
  const md = at && asOf(model, at);
  const mv = md && t(at) - t(md.date) < 864e5 * 100 ? md : null;
  const ax = at && X(at);
  const ay = at && Math.min(tm ? Y(tm.value_eur) : Infinity, mv ? Y(mv.value_eur) : Infinity);

  return (
    <div className="vc">
      {longer && <RangeToggle value={range} onPick={k => { setRange(k); setHl(null); }} />}
      <div className="vc-plot" ref={box} onPointerMove={onMove} onPointerLeave={() => setHl(null)}>
        {w > 0 && (
          <svg width={w} height={H} role="img" tabIndex={0} onKeyDown={onKey} onBlur={() => setHl(null)}
            aria-label={`Market value from ${monthYear(values[0].date)} to ${monthYear(last.date)}: peak ${euros(peak.value_eur)} in ${monthYear(peak.date)}, latest ${euros(last.value_eur)}.${model.length ? ` Performance value ${euros(model.at(-1).value_eur)} on ${monthYear(model.at(-1).date)}.` : ""} Use the arrow keys to step through dates.`}>
            {bandB > bandA && <rect className="vc-band" x="0" y={PAD.t} width="1" height={ih} style={{ transform: `translateX(${bandA}px) scaleX(${bandB - bandA})` }} />}
            {ticks.map(v => (
              <g key={v}>
                <line className="vc-grid" x1={PAD.l} x2={PAD.l + iw} y1={Y(v)} y2={Y(v)} />
                <text className="vc-ax" x={PAD.l - 8} y={Y(v)} dy="0.32em" textAnchor="end">{v ? euros(v) : "€0"}</text>
              </g>
            ))}
            {axis.map(([d, label]) => {
              const x = X(d);
              return x >= PAD.l && x <= PAD.l + iw
                ? <text key={d} className="vc-ax" x={x} y={H - 6} textAnchor="middle">{label}</text> : null;
            })}
            <path className="vc-area" d={area} />
            <path className="vc-line" d={line} />
            <circle className="vc-end" cx={pts.at(-1)[0]} cy={pts.at(-1)[1]} r="4" />
            {model.length > 0 && <path className="vc-model" d={mline} />}
            {mpts.map(([x, y], i) => <circle key={model[i].date} className="vc-mpt" cx={x} cy={y} r="2.5" />)}
            {at && (
              <g>
                <line className="vc-cross" x1={ax} x2={ax} y1={PAD.t} y2={PAD.t + ih} />
                {tm && <circle className="vc-dot" cx={ax} cy={Y(tm.value_eur)} r="5" />}
                {mv && <circle className="vc-mdot" cx={X(mv.date)} cy={Y(mv.value_eur)} r="5" />}
              </g>
            )}
          </svg>
        )}
        {at && (
          <div className="vc-tip" role="status" style={{ left: Math.min(Math.max(ax, 80), w - 80), top: ay }}>
            <span className="vc-tip-row"><i className="vc-k-tm" />Transfermarkt <b>{tm ? euros(tm.value_eur) : "—"}</b></span>
            {model.length > 0 && <span className="vc-tip-row"><i className="vc-k-model" />Performance <b>{mv ? estimate(mv.value_eur) : "—"}</b></span>}
            {monthYear(at)}
          </div>
        )}
      </div>
      {model.length > 0 && (
        <p className="vc-legend">
          <span><i className="vc-k-tm" />Transfermarkt value</span>
          <span><i className="vc-k-model" />Performance value, a rough guide from his football (each point made before its date)</span>
        </p>
      )}
    </div>
  );
}
