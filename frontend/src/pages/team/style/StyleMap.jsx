import { useMemo } from "react";
import ClubBadge from "../../../shared-components/ClubBadge.jsx";
import { LABELS } from "../../../helpers/styles.js";

// Crests that would overlap are pushed apart a little. Sizes are shares of the map's width, so one layout fits every screen.
const RATIO = 1.2, SIZE = 7, BIG = 10;
const ticks = ([a, b], step) => Array.from({ length: Math.round((b - a) / step) + 1 }, (_, i) => a + i * step);

// the axes, the lines between tags, and where each crest goes
function draw(teams, team) {
  const names = Object.keys(teams).filter(n => teams[n].possession != null && teams[n].long != null);
  // round axis ends just outside the league's lowest and highest
  const ends = (field, step) => {
    const all = names.map(n => teams[n][field]);
    return [Math.floor((Math.min(...all) - step / 5) / step) * step, Math.ceil((Math.max(...all) + step / 5) / step) * step];
  };
  const X = ends("possession", 5), Y = ends("long", 5);
  const x = v => (v - X[0]) / (X[1] - X[0]) * 100;
  const y = v => (v - Y[0]) / (Y[1] - Y[0]) * 100;

  // a line sits halfway between the last club with the tag and the first without it
  const edge = (field, tag) => {
    const on = [], off = [];
    for (const n of names) (teams[n].tags.includes(tag) ? on : off).push(teams[n][field]);
    return tag === "Short" ? (Math.max(...on) + Math.min(...off)) / 2 : (Math.min(...on) + Math.max(...off)) / 2;
  };
  const ball = x(edge("possession", "Possession")), long = y(edge("long", "Direct")), short = y(edge("long", "Short"));

  const p = names.map(n => ({ n, px: x(teams[n].possession), py: y(teams[n].long) / RATIO, r: (n === team ? BIG : SIZE) / 2 }));
  // Close calls can sit just across a line, because a club keeps its tag until it's clearly past it. Every crest is
  // drawn on its own side, and a nudge must not carry it out again.
  const hold = () => {
    for (const c of p) {
      const has = k => teams[c.n].tags.includes(k);
      c.px = has("Possession") ? Math.max(c.px, ball + .4) : Math.min(c.px, ball - .4);
      const low = has("Direct") ? long : has("Short") ? 0 : short, high = has("Direct") ? 100 : has("Short") ? short : long;
      c.py = Math.min(Math.max(c.py, (low + .4) / RATIO), (high - .4) / RATIO);
    }
  };
  hold();
  // a crest trapped between a line and a neighbour slides along the line, which takes more rounds
  for (let pass = 0; pass < 600; pass++) {
    p.forEach((a, i) => p.slice(i + 1).forEach(b => {
      const dx = b.px - a.px || .01, dy = b.py - a.py, gap = Math.hypot(dx, dy), over = a.r + b.r - gap;
      if (over <= 0) return;
      const share = a.n === team ? [.1, .9] : b.n === team ? [.9, .1] : [.5, .5]; // the club in focus barely moves
      a.px -= dx / gap * over * share[0]; a.py -= dy / gap * over * share[0];
      b.px += dx / gap * over * share[1]; b.py += dy / gap * over * share[1];
    }));
    hold();
  }
  return { X, Y, x, y, ball, long, short, crests: p.map(c => ({ n: c.n, size: c.r * 2, left: c.px, bottom: c.py * RATIO })) };
}

// Every club by possession and long balls; the areas are the tags, and they can overlap. The current club is ringed. It's a picture only: crests aren't links.
export default function StyleMap({ styles: { teams, average }, team }) {
  const s = teams[team];
  const { X, Y, x, y, ball, long, short, crests } = useMemo(() => draw(teams, team), [teams, team]);
  const zone = (k, style) => <div className={"sm-zone " + k + (s.tags.includes(k) ? " on" : "")} style={style}><span>{LABELS[k]}</span></div>;
  return <figure className="sm">
    <div className="sm-grid" aria-hidden="true">
      <div className="sm-title-y">Long balls (% of passes)</div>
      <div className="sm-ticks-y">{ticks(Y, 5).map(v => <span key={v} style={{ bottom: y(v) + "%" }}>{v}%</span>)}</div>
      <div className="sm-plot" style={{ aspectRatio: RATIO, "--ball": ball + "%" }}>
        {zone("Possession", { left: ball + "%", right: 0, top: 0, bottom: 0 })}
        {zone("Direct", { left: 0, right: 0, top: 0, bottom: long + "%" })}
        {zone("Short", { left: 0, right: 0, bottom: 0, height: short + "%" })}
        {zone("Mixed", { left: 0, width: ball + "%", bottom: short + "%", height: long - short + "%" })}
        {crests.map(c => <span key={c.n} data-club={c.n} className={"sm-club" + (c.n === team ? " me" : "")}
          style={{ left: c.left + "%", bottom: c.bottom + "%", width: c.size + "%" }}><ClubBadge team={c.n} /></span>)}
      </div>
      <div className="sm-ticks-x">{ticks(X, 10).map(v => <span key={v} style={{ left: x(v) + "%" }}>{v}%</span>)}</div>
      <div className="sm-title-x">Average possession</div>
    </div>
    <figcaption><strong>{team}</strong> {Math.round(s.possession)}% possession · {Math.round(s.long)}% long balls
      <div><strong>League average</strong> {Math.round(average.possession)}% possession · {Math.round(average.long)}% long balls</div>
      <span className="visually-hidden">. Tagged {s.tags.map(k => LABELS[k]).join(", ")} on a map of all {crests.length} clubs.</span></figcaption>
  </figure>;
}
