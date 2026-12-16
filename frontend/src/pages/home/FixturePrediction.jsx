import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import { matchUrl, onLink } from "../../helpers/nav.js";

const pct = p => `${Math.round(p * 100)}%`;

// a team's win chance at the row's edge; bright when it's the Genie's most likely result
// the home/away label shows once at the top of the list, so here it's only for screen readers
function Chance({ side, value, on }) {
  return (
    <span className={`ch${on ? " on" : ""}`}>
      <span className="visually-hidden">Genie: {side} win </span>{pct(value)}
    </span>
  );
}

// an upcoming fixture with the Genie's chances; tap the row for the draw, the bar and the Elo ratings,
// or the time in the middle for the match page
export default function FixturePrediction({ m, p, time }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const outcomes = [
    { key: "H", label: "Home win", value: p.home_win },
    { key: "D", label: "Draw", value: p.draw },
    { key: "A", label: "Away win", value: p.away_win },
  ];
  const pickName = p.pick === "H" ? `${p.home_team} win` : p.pick === "A" ? `${p.away_team} win` : "Draw";
  return (
    <div className={`fx-x${open ? " open" : ""}`}>
      <div className="fx-row">
        <button className="fx fx-exp" aria-expanded={open} aria-controls={id} onClick={() => setOpen(o => !o)}>
          <span className="h"><Chance side="Home" value={p.home_win} on={p.pick === "H"} /><span className="name">{m.home_team}</span><ClubBadge team={m.home_team} /></span>
          <span className="mid">{time}</span>
          <span className="a"><ClubBadge team={m.away_team} /><span className="name">{m.away_team}</span><Chance side="Away" value={p.away_win} on={p.pick === "A"} /></span>
          <ChevronDown className="chev" size={16} strokeWidth={2.2} aria-hidden="true" />
        </button>
        {/* sits over the time; a sibling of the row button, since a link can't go inside a button */}
        <a className="fx-go" href={matchUrl(m.home_team, m.away_team)} onClick={onLink} aria-label={`Match page, ${m.home_team} v ${m.away_team}`} />
      </div>
      <div className="xd" id={id} role="region" aria-label={`Genie detail, ${m.home_team} v ${m.away_team}`}>
        <div>
          <div className="xd-in">
            {/* the three-part bar; the Genie's most likely result is the bright part */}
            <div className="cbar" aria-hidden="true">
              {outcomes.map(o => <span key={o.key} className={o.key === p.pick ? "on" : ""} style={{ flexGrow: o.value }} />)}
            </div>
            <dl>
              {outcomes.map(o => <div key={o.key} className={o.key === p.pick ? "on" : ""}><dt>{o.label}</dt><dd>{pct(o.value)}</dd></div>)}
            </dl>
            <p>Genie's pick: <strong>{pickName}</strong> · Elo {p.home_elo} v {p.away_elo}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
