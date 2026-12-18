import { estimate } from "../../helpers/api.js";
import "./value.css";

// +39% / −11% from a multiplying factor
const effect = f => {
  const pct = Math.round((f - 1) * 100);
  return pct === 0 ? "±0%" : `${pct > 0 ? "+" : "−"}${Math.abs(pct)}%`;
};

// what each part covers, for readers who want to know what "Club strength" means here
const ABOUT = {
  "Market level": "how high prices are across the league right now",
  "Club strength": "how strong his club is",
  "Playing time and role": "how much he plays and starts",
  "Match ratings": "his match ratings, this season and last",
  "Age and experience": "his age and Premier League experience",
  Attacking: "goals, chances and shots per 90",
  Defending: "tackles, interceptions and duels per 90",
  Goalkeeping: "saves per 90",
  Position: "what his position usually costs",
};

// the position row in words: his group, and whether the market pays it more or less than its stats alone show.
// Goals, duels and so on are already counted under Attacking and Defending, so this is only what's left over
const GROUP = {
  Goalkeeper: "Goalkeepers", "Centre-back": "Centre-backs", "Full-back": "Full-backs",
  "Central midfield": "Central midfielders", "Winger / attacking mid": "Wingers and attacking midfielders", Striker: "Strikers",
};
function positionNote(part) {
  const group = GROUP[part.top[0]] ?? "Players in his position";
  const pct = Math.round((part.factor - 1) * 100);
  if (Math.abs(pct) < 2) return `${group} cost about what their stats alone suggest`;
  return `${group} usually cost ${pct > 0 ? "more" : "less"} than their stats alone suggest (stats are counted in the other rows)`;
}

// one effect as a bar from the centre: right and green when it raises his value, left and red when it lowers it
function Row({ label, sub, factor, scale }) {
  const size = Math.min(Math.abs(Math.log(factor)) / scale, 1) * 50;
  const up = factor >= 1;
  return (
    <li className="vb-row">
      <span className="vb-name">{label}{sub && <small>{sub}</small>}</span>
      <span className="vb-bar" aria-hidden="true">
        <i className={up ? "up" : "down"} style={up ? { left: "50%", width: `${size}%` } : { right: "50%", width: `${size}%` }} />
      </span>
      <b className={`vb-eff ${up ? "up" : "down"}`}>{effect(factor)}</b>
    </li>
  );
}

// how the Genie got his numbers: its football value as a typical player's value times one effect per part of his
// game (they multiply), then lined up with players priced like him. The next-update forecast's blend is left out on
// purpose (owner, 18 Dec 2026): its members are model internals that don't help a fan.
// v is /player's valuation block; id lets "Open profile" in the home popup jump here
export default function ValueBreakdown({ v }) {
  const b = v?.breakdown;
  if (!b) return null;
  // small effects (under 2%) are folded into one row so the list stays readable
  const big = b.parts.filter(p => Math.abs(p.factor - 1) >= 0.02);
  const small = b.parts.filter(p => Math.abs(p.factor - 1) < 0.02);
  const smallFactor = small.reduce((f, p) => f * p.factor, 1);
  const scale = Math.max(...b.parts.map(p => Math.abs(Math.log(p.factor))), Math.abs(Math.log(b.adjust)), 0.05);

  return (
    <section className="mx-panel pl-card vb" id="value-breakdown" tabIndex={-1} aria-labelledby="vb-h">
      <div className="pl-card-h"><h2 id="vb-h">How the Genie got its numbers</h2></div>

      <div className="vb-block">
        <h3>Performance value: {estimate(v.performance_eur)}</h3>
        <p className="vb-intro">
          It starts from a typical Premier League player and adjusts for each part of his game this season. The effects multiply.
        </p>
        <p className="vb-start"><span>Typical Premier League player</span><b>{estimate(b.baseline_eur)}</b></p>
        <ul className="vb-list">
          {big.map(p => (
            <Row key={p.part} label={p.part} factor={p.factor} scale={scale}
              sub={p.part === "Position" ? positionNote(p) : p.top.length ? `Mainly ${p.top.join(", ")}` : ABOUT[p.part]} />
          ))}
          {small.length > 0 && <Row label="Smaller effects" sub={small.map(p => p.part === "Position" ? `Position (${p.top[0] ?? "—"})` : p.part).join(", ")} factor={smallFactor} scale={scale} />}
          <Row label="Lined up with players priced like him"
            sub={b.calibrated
              ? "Includes a correction for past errors among similarly priced players with similar minutes at this stage of the season"
              : "So he's compared with players at his price level today"}
            factor={b.adjust} scale={scale} />
        </ul>
        <p className="vb-total"><span>Performance value</span><b>{estimate(v.performance_eur)}</b></p>
        <p className="vb-intro">A rough guide to what his football points to, not a price. Transfermarkt's next update usually moves only a small part of the way.</p>
      </div>

    </section>
  );
}
