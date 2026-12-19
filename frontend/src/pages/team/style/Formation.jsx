import { onLink, playerUrl } from "../../../helpers/nav.js";
import { Portrait } from "../../match/Report.jsx";
import Game from "./Game.jsx";

const times = n => n === 1 ? "1 match" : `${n} matches`;
// keeps "van Dijk" and "De Bruyne" whole
const surname = name => name.match(/ ((?:(?:van|von|de|den|der|dos|da|di|el|la|le) )*\S+)$/i)?.[1] ?? name;

function Player({ p }) {
  const body = <><Portrait photos={p.photos} /><strong>{surname(p.name)}</strong><small>{p.starts} start{p.starts !== 1 && "s"}</small></>;
  return <li>{p.id ? <a href={playerUrl(p.id)} onClick={onLink}>{body}</a> : <span>{body}</span>}</li>;
}

export default function Formation({ d }) {
  const [main, ...others] = d.formations;
  if (!main) return null;
  const total = d.formations.reduce((sum, f) => sum + f.matches, 0);
  // slots read "line:place", counted from the goalkeeper and from the left; the pitch is drawn attacking upwards
  const lines = {};
  for (const p of d.eleven ?? []) (lines[p.slot.split(":")[0]] ??= []).push(p);
  const rows = Object.values(lines).reverse()
    .map(line => [...line].sort((a, b) => a.slot.split(":")[1] - b.slot.split(":")[1]));
  return <section className="rp-block fm">
    <div>
      <h3>Usual formation</h3>
      <p className="fm-shape">{main.shape}</p>
      <p>{main.matches === total ? `Started every league match this way (${total}).` : `Started ${main.matches} of ${total} league matches this way.`}</p>
      {others.length > 0 && <>
        <h4>Also used</h4>
        <ul className="fm-others">{others.map(f => <li key={f.shape}>
          <strong>{f.shape}</strong><span>{times(f.matches)}</span>
          <div className="sp-games">{d.matches.filter(m => m.formation === f.shape).map(m => <Game key={m.date} team={d.team} m={m} />)}</div>
        </li>)}</ul>
      </>}
      {d.eleven && <p className="mx-muted">The pitch shows the most-used player in each position, so it may not be the next line-up. Starts count that position in a {main.shape} only.</p>}
    </div>
    {d.eleven && <div className="rp-pitch fm-pitch">{rows.map((line, i) => <ul key={i}>{line.map(p => <Player key={p.slot} p={p} />)}</ul>)}</div>}
  </section>;
}
