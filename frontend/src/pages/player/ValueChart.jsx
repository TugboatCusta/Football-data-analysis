import { useEffect, useRef, useState } from "react";
import { euros } from "../../helpers/api.js";
import { monthYear } from "../../helpers/time.js";

const H = 210, PAD = { t: 14, r: 16, b: 26, l: 52 };
const t = d => new Date(d + "T00:00:00Z").getTime();

// 0 to a round number above the highest value, in 3-5 steps
function yTicks(max) {
  const raw = max / 4, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw);
  return Array.from({ length: Math.ceil(max / step) + 1 }, (_, i) => i * step);
}

// Transfermarkt value over time as a step line: a valuation holds until the next one.
// The chosen season is shaded; hover or arrow keys pick a valuation.
export default function ValueChart({ values, season }) {
  const box = useRef(null);
  const [w, setW] = useState(0);
  const [hl, setHl] = useState(null);

  // with no valuations the chart box is never drawn, so there is nothing to measure
  const hasValues = values.length > 0;
  useEffect(() => {
    if (!hasValues || !box.current) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(box.current);
    return () => ro.disconnect();
  }, [hasValues]);

  if (!values.length) return <p className="mx-muted">Transfermarkt has no market value on record for him.</p>;

  const x0 = t(values[0].date), x1 = Math.max(t(values.at(-1).date), x0 + 864e5 * 180);
  const ticks = yTicks(Math.max(...values.map(v => v.value_eur)));
  const yMax = ticks.at(-1);
  const iw = Math.max(w - PAD.l - PAD.r, 1), ih = H - PAD.t - PAD.b;
  const X = d => PAD.l + ((t(d) - x0) / (x1 - x0)) * iw;
  const Y = v => PAD.t + ih - (v / yMax) * ih;

  const pts = values.map(v => [X(v.date), Y(v.value_eur)]);
  const line = pts.map(([x, y], i) => (i ? `H${x}V${y}` : `M${x},${y}`)).join("");
  const area = `${line}V${PAD.t + ih}H${pts[0][0]}Z`;

  // a year label every year, or every few years on a long career
  const y0 = new Date(x0).getUTCFullYear() + 1, y1 = new Date(x1).getUTCFullYear();
  const every = Math.max(1, Math.ceil((y1 - y0 + 1) / Math.max(1, Math.floor(iw / 64))));
  const years = [];
  for (let y = y0; y <= y1; y += every) years.push(y);

  // the chosen season runs July to June
  const sy = Number(season.slice(0, 4));
  const bandA = Math.max(PAD.l, X(`${sy}-07-01`)), bandB = Math.min(PAD.l + iw, X(`${sy + 1}-06-30`));

  const nearest = px => pts.reduce((best, [x], i) => (Math.abs(x - px) < Math.abs(pts[best][0] - px) ? i : best), 0);
  const onMove = e => setHl(nearest(e.clientX - box.current.getBoundingClientRect().left));
  const onKey = e => {
    const i = hl ?? values.length - 1;
    if (e.key === "ArrowLeft") { setHl(Math.max(0, i - 1)); e.preventDefault(); }
    if (e.key === "ArrowRight") { setHl(Math.min(values.length - 1, i + 1)); e.preventDefault(); }
    if (e.key === "Home") { setHl(0); e.preventDefault(); }
    if (e.key === "End") { setHl(values.length - 1); e.preventDefault(); }
    if (e.key === "Escape") setHl(null);
  };
  const peak = values.reduce((a, b) => (b.value_eur > a.value_eur ? b : a));
  const last = values.at(-1);
  const active = hl != null ? values[hl] : null;

  return (
    <div className="vc">
      <div className="vc-plot" ref={box} onPointerMove={onMove} onPointerLeave={() => setHl(null)}>
        {w > 0 && (
          <svg width={w} height={H} role="img" tabIndex={0} onKeyDown={onKey} onBlur={() => setHl(null)}
            aria-label={`Market value from ${monthYear(values[0].date)} to ${monthYear(last.date)}: peak ${euros(peak.value_eur)} in ${monthYear(peak.date)}, latest ${euros(last.value_eur)}. Use the arrow keys to step through valuations.`}>
            {bandB > bandA && <rect className="vc-band" x="0" y={PAD.t} width="1" height={ih} style={{ transform: `translateX(${bandA}px) scaleX(${bandB - bandA})` }} />}
            {ticks.map(v => (
              <g key={v}>
                <line className="vc-grid" x1={PAD.l} x2={PAD.l + iw} y1={Y(v)} y2={Y(v)} />
                <text className="vc-ax" x={PAD.l - 8} y={Y(v)} dy="0.32em" textAnchor="end">{v ? euros(v) : "€0"}</text>
              </g>
            ))}
            {years.map(y => {
              const x = X(`${y}-01-01`);
              return x >= PAD.l && x <= PAD.l + iw
                ? <text key={y} className="vc-ax" x={x} y={H - 6} textAnchor="middle">{y}</text> : null;
            })}
            <path className="vc-area" d={area} />
            <path className="vc-line" d={line} />
            <circle className="vc-end" cx={pts.at(-1)[0]} cy={pts.at(-1)[1]} r="4" />
            {active && (
              <g>
                <line className="vc-cross" x1={pts[hl][0]} x2={pts[hl][0]} y1={PAD.t} y2={PAD.t + ih} />
                <circle className="vc-dot" cx={pts[hl][0]} cy={pts[hl][1]} r="5" />
              </g>
            )}
          </svg>
        )}
        {active && (
          <div className="vc-tip" role="status" style={{ left: Math.min(Math.max(pts[hl][0], 70), w - 70), top: pts[hl][1] }}>
            <b>{euros(active.value_eur)}</b>{monthYear(active.date)}
          </div>
        )}
      </div>
    </div>
  );
}
