import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRight, RotateCw } from "lucide-react";
import { getJson } from "../../helpers/api.js";
import { COLS, ROWS, SCALE, colour, countCells, smooth, thirds } from "../../helpers/heatmap.js";
import "./heatmap.css";

// drawn small and stretched by the browser: the map is blurred anyway, and slow phones draw it about three times faster
const WIDTH = 210, HEIGHT = 136;
// a player Sportmonks hasn't listed yet has no id
const playerKey = p => String(p.id ?? p.name);

const Lines = () => <g className="hm-lines">
  <rect x=".6" y=".6" width="103.8" height="66.8" />
  <path d="M52.5 .6V67.4M.6 13.8H16.5V54.2H.6M104.4 13.8H88.5V54.2H104.4M.6 24.8H5.5V43.2H.6M104.4 24.8H99.5V43.2H104.4M16.5 26.7A9.15 9.15 0 0 1 16.5 41.3M88.5 26.7A9.15 9.15 0 0 0 88.5 41.3" />
  <circle cx="52.5" cy="34" r="9.15" />
</g>;

function HeatPitch({ cells, label }) {
  const canvas = useRef(null);
  const [tip, setTip] = useState(null);
  const counts = useMemo(() => countCells(cells), [cells]);
  useEffect(() => {
    const ctx = canvas.current.getContext("2d");
    const image = ctx.createImageData(WIDTH, HEIGHT);
    smooth(counts, WIDTH, HEIGHT).forEach((v, i) => image.data.set([...colour(v), 255], i * 4));
    ctx.putImageData(image, 0, 0);
  }, [counts]);
  const point = e => {
    const box = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - box.left) / box.width, y = (e.clientY - box.top) / box.height;
    if (x < 0 || x >= 1 || y < 0 || y >= 1) return setTip(null);
    setTip({ x, y, n: counts[Math.floor(y * ROWS) * COLS + Math.floor(x * COLS)] });
  };
  return <div className="hm-pitch" onPointerMove={point} onPointerDown={point} onPointerLeave={e => { if (e.pointerType !== "touch") setTip(null); }}>
    <canvas ref={canvas} width={WIDTH} height={HEIGHT} aria-hidden="true" />
    <svg viewBox="0 0 105 68" role="img" aria-label={label}>
      <Lines />
      {tip && <rect className="hm-cell" x={Math.floor(tip.x * COLS) * 105 / COLS} y={Math.floor(tip.y * ROWS) * 68 / ROWS} width={105 / COLS} height={68 / ROWS} />}
    </svg>
    {tip && <span className="hm-tip" aria-hidden="true" style={{ left: `clamp(56px, ${tip.x * 100}%, 100% - 56px)`, top: `max(${tip.y * 100}%, 42px)` }}>
      {tip.n} {tip.n === 1 ? "action" : "actions"}</span>}
  </div>;
}

// Where a team or one player was involved. Shown only when this database has heatmaps (m.heatmap isn't null)
export default function Heatmap({ m }) {
  const [state, setState] = useState({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [side, setSide] = useState("home");
  const [player, setPlayer] = useState("");
  const home = m.home.name, away = m.away.name, date = m.kickoff?.slice(0, 10);

  useEffect(() => {
    if (!m.heatmap) return;
    const abort = new AbortController();
    getJson(`/match/heatmap?${new URLSearchParams({ home, away, date })}`, abort.signal)
      .then(d => setState({ status: "ready", d }))
      .catch(() => { if (!abort.signal.aborted) setState({ status: "error" }); });
    return () => abort.abort();
  }, [m.heatmap, home, away, date, attempt]);

  const team = state.d?.[side];
  const chosen = team?.players.find(p => playerKey(p) === player);
  const cells = chosen?.cells ?? team?.cells ?? [];
  const name = chosen?.name ?? m[side].name;
  const [own, middle, attacking] = thirds(cells);

  return <section className="rp-block hm">
    <div className="hm-top">
      <h3>Heatmap</h3>
      {m.heatmap && <div className="hm-pick">
        <div className="rp-options" role="group" aria-label="Team">{["home", "away"].map(s =>
          <button key={s} aria-pressed={side === s} onClick={() => { setSide(s); setPlayer(""); }}>{m[s].name}</button>)}</div>
        {team?.players.length > 0 && <select aria-label="Player" value={player} onChange={e => setPlayer(e.target.value)}>
          <option value="">Whole team</option>
          {team.players.map(p => <option key={playerKey(p)} value={playerKey(p)}>{p.name}</option>)}
        </select>}
      </div>}
    </div>
    {!m.heatmap && <p className="hm-none">No heatmap for this match.</p>}
    {m.heatmap && state.status === "loading" && <div className="hm-pitch" role="status"><span className="visually-hidden">Loading heatmap…</span></div>}
    {state.status === "error" && <div className="hm-none" role="alert">
      <p>Couldn't load the heatmap.</p>
      <button className="retry" onClick={() => { setState({ status: "loading" }); setAttempt(a => a + 1); }}><RotateCw size={16} aria-hidden="true" />Try again</button>
    </div>}
    {state.status === "ready" && !cells.length && <p className="hm-none">No heatmap for {name} in this match.</p>}
    {state.status === "ready" && cells.length > 0 && <>
      <HeatPitch key={`${side}|${player}`} cells={cells} label={`${name}, attacking to the right: ${own}% of actions in their own third, ${middle}% in the middle third, ${attacking}% in the attacking third`} />
      <p className="hm-dir" aria-hidden="true">Attacking<ArrowRight size={14} strokeWidth={2.2} /></p>
      <div className="hm-thirds">{[["Own third", own], ["Middle third", middle], ["Attacking third", attacking]].map(([label, n]) =>
        <div key={label}><b>{n}%</b>{label}</div>)}</div>
      <div className="hm-foot">
        <span className="hm-key">Less<i style={{ background: SCALE }} />More</span>
        <p className="mx-muted">{chosen ? `Where ${name} was involved: ${cells.length} ${cells.length === 1 ? "action" : "actions"}.` : "Where outfield players were involved. Goalkeeper left out."}</p>
      </div>
    </>}
  </section>;
}
