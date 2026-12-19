import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import FixtureTeam from "./FixtureTeam.jsx";
import { matchUrl, onLink } from "../../helpers/nav.js";
import { percentages } from "../../helpers/predictions.js";

// a team's win chance at the row's edge; bright when it's the Genie's most likely result
// the home/away label shows once at the top of the list, so here it's only for screen readers
function Chance({ side, value, on }) {
  return (
    <span className={`ch${on ? " on" : ""}`}>
      <span className="visually-hidden">Genie: {side} win </span>{value}%
    </span>
  );
}

// an upcoming fixture with the Genie's chances; tap the row for the draw, the bar and the Elo ratings,
// or the time in the middle for the match page
export default function FixturePrediction({ m, p, time, note }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const display = percentages(p);
  const outcomes = [
    { key: "H", label: "Home win", value: p.home_win },
    { key: "D", label: "Draw", value: p.draw },
    { key: "A", label: "Away win", value: p.away_win },
  ];
  const pickName = p.pick === "H" ? `${p.home_team} win` : p.pick === "A" ? `${p.away_team} win` : "Draw";
  return (
    <div className={`fx-x${open ? " open" : ""}`}>
      {/* Only the arrow expands the forecast. Clubs and kickoff have separate destinations. */}
      <div className="fx-row">
        <div className="fx fx-exp">
          <span className="h"><Chance side="Home" value={display[0]} on={p.pick === "H"} /><FixtureTeam team={m.home_team} home tags /></span>
          <a className="mid fx-time" href={matchUrl(m.home_team, m.away_team)} onClick={onLink} aria-label={`${time}${note ? `, ${note}` : ""}, match page, ${m.home_team} v ${m.away_team}`}>{time}{note && <small className="fx-note">{note}</small>}</a>
          <span className="a"><FixtureTeam team={m.away_team} tags /><Chance side="Away" value={display[2]} on={p.pick === "A"} /></span>
          <button className="fx-open" aria-expanded={open} aria-controls={id} aria-label={`Genie detail, ${m.home_team} v ${m.away_team}`} onClick={() => setOpen(o => !o)}>
            <ChevronDown className="chev" size={16} strokeWidth={2.2} aria-hidden="true" />
          </button>
        </div>
      </div>
      <div className="xd" id={id} role="region" aria-hidden={!open} aria-label={`Genie detail, ${m.home_team} v ${m.away_team}`}>
        <div>
          <div className="xd-in">
            {/* the three-part bar; the Genie's most likely result is the bright part */}
            <div className="cbar" aria-hidden="true">
              {outcomes.map(o => <span key={o.key} className={o.key === p.pick ? "on" : ""} style={{ flexGrow: o.value }} />)}
            </div>
            <dl>
              {outcomes.map((o, i) => <div key={o.key} className={o.key === p.pick ? "on" : ""}><dt>{o.label}</dt><dd>{display[i]}%</dd></div>)}
            </dl>
            <p>Genie's pick: <strong>{pickName}</strong> · Elo {p.home_elo} v {p.away_elo}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
