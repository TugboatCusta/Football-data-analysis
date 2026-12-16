import { useId, useRef, useState } from "react";
import GenieInfo from "../home/GenieInfo.jsx";
import { Centre, Chances, Club, FormStrip, Meetings, StatsCompare, TableLine, When } from "./MatchParts.jsx";
import Squads from "./Squads.jsx";

// an earlier season's match has no Players tab: the squads shown are this season's
const tabsFor = m => [{ id: "overview", label: "Overview" }, ...(m.current_season ? [{ id: "players", label: "Players" }] : [])];

// crests either side, score or time in the middle
function Header({ m }) {
  return (
    <header className="mx-head">
      <div className="mx-side"><Club name={m.home.name} big />{m.current_season && <span className="mx-tl"><TableLine t={m.home} /></span>}</div>
      <div className="mx-mid">
        <Centre m={m} />
        <span className="mx-when"><When m={m} /></span>
      </div>
      <div className="mx-side"><Club name={m.away.name} big />{m.current_season && <span className="mx-tl"><TableLine t={m.away} /></span>}</div>
    </header>
  );
}

// the two teams side by side down a centre line, home on the left and away on the right
function Overview({ m }) {
  const p = m.prediction;
  const pts = t => t.last_five.reduce((s, r) => s + ({ W: 3, D: 1, L: 0 }[r.result]), 0);
  const goals = (t, k) => t.last_five.reduce((s, r) => s + r[k], 0);
  // [label, home, away, home minus away where higher is better]
  const rows = [
    p && ["Genie win chance", `${Math.round(p.home_win * 100)}%`, `${Math.round(p.away_win * 100)}%`, p.home_win - p.away_win],
    p && ["Elo rating", p.home_elo, p.away_elo, p.home_elo - p.away_elo],
    // the table is this season's, so these rows only make sense for this season's matches
    m.current_season && ["League position", m.home.position ?? "—", m.away.position ?? "—", (m.away.position ?? 99) - (m.home.position ?? 99)],
    m.current_season && ["Points", m.home.points ?? "—", m.away.points ?? "—", (m.home.points ?? 0) - (m.away.points ?? 0)],
    m.current_season && ["Goal difference", m.home.goal_difference ?? "—", m.away.goal_difference ?? "—", (m.home.goal_difference ?? 0) - (m.away.goal_difference ?? 0)],
    ["Points, last 5", pts(m.home), pts(m.away), pts(m.home) - pts(m.away)],
    ["Scored, last 5", goals(m.home, "goals_for"), goals(m.away, "goals_for"), goals(m.home, "goals_for") - goals(m.away, "goals_for")],
    ["Conceded, last 5", goals(m.home, "goals_against"), goals(m.away, "goals_against"), goals(m.away, "goals_against") - goals(m.home, "goals_against")],
  ].filter(Boolean);
  return (
    <>
      {p && (
        <div className="mx-pad mx-cmp-chances">
          <div className="mx-genie-h"><GenieInfo trainedUpTo={p.trained_up_to} /></div>
          <Chances p={p} />
        </div>
      )}
      <table className="mx-cmp">
        <caption className="visually-hidden">{m.home.name} and {m.away.name} compared</caption>
        <thead className="visually-hidden"><tr><th scope="col">{m.home.name}</th><th scope="col">Measure</th><th scope="col">{m.away.name}</th></tr></thead>
        <tbody>
          {rows.map(([label, a, b, edge]) => (
            <tr key={label}>
              <td className={edge > 0 ? "lead" : ""}>{a}</td>
              <th scope="row">{label}</th>
              <td className={edge < 0 ? "lead" : ""}>{b}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <section className="mx-pad"><h3 className="mx-h">Last five</h3><FormStrip m={m} /></section>
      <section className="mx-pad"><h3 className="mx-h">Head-to-head</h3><Meetings m={m} /></section>
      {m.finished && <section className="mx-pad"><h3 className="mx-h">Match stats</h3><StatsCompare m={m} /></section>}
    </>
  );
}

// the match page body: header, then Overview and Players tabs
export default function MatchView({ m }) {
  const [tab, setTab] = useState("overview");
  const base = useId();
  const refs = useRef({});
  // arrow keys move between tabs, as tab lists do
  const TABS = tabsFor(m);
  const onKey = e => {
    const i = TABS.findIndex(t => t.id === tab);
    const n = e.key === "ArrowRight" ? (i + 1) % TABS.length : e.key === "ArrowLeft" ? (i + TABS.length - 1) % TABS.length : -1;
    if (n < 0) return;
    setTab(TABS[n].id);
    refs.current[TABS[n].id].focus();
  };
  return (
    <div className="mx-panel">
      <Header m={m} />
      {/* with a single section there's nothing to switch, so no tab bar */}
      {TABS.length > 1 ? (
        <>
          <div className="mx-tabs" role="tablist" aria-label="Match sections" onKeyDown={onKey}>
            {TABS.map(t => (
              <button key={t.id} ref={el => { refs.current[t.id] = el; }} role="tab" id={`${base}-${t.id}`} aria-selected={tab === t.id}
                aria-controls={`${base}-p`} tabIndex={tab === t.id ? 0 : -1} onClick={() => setTab(t.id)}>{t.label}</button>
            ))}
          </div>
          <div role="tabpanel" id={`${base}-p`} aria-labelledby={`${base}-${tab}`}>
            {tab === "overview" ? <Overview m={m} /> : <div className="mx-pad"><Squads home={m.home.name} away={m.away.name} /></div>}
          </div>
        </>
      ) : <Overview m={m} />}
    </div>
  );
}
