import { useId, useRef, useState } from "react";
import { Centre, Club, TableLine, When } from "./MatchParts.jsx";
import { Upcoming, Countdown } from "./Upcoming.jsx";
import { Report, Scorers } from "./Report.jsx";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";

const reportTabs = ["Overview","Timeline","Lineups","Stats","Players","H2H"].map(label => ({label,id:label.toLowerCase()}));
const previewTabs = ["Overview","Predictions","Team stats","Players","H2H"].map(label => ({label,id:label.toLowerCase().replace(" ","-")}));

// crests either side, score or time in the middle
function Header({ m }) {
  return (
    <header className="mx-head">
      <div className="mx-side">
        <Club name={m.home.name} big />
        <small className="mx-tl">Home</small>
        {m.finished ? <Scorers m={m} side="home" /> : m.current_season && <span className="mx-tl"><TableLine t={m.home} /></span>}
      </div>
      <div className="mx-mid">
        <Centre m={m} />
        {!m.finished && <Countdown kickoff={m.kickoff}/>}
        <span className="mx-when"><When m={m} /></span>
        {m.finished && m.stats && <span className="mx-tl">HT {m.stats.half_time.join("–")} {m.stats.referee && <> · {m.stats.referee}</>}</span>}
      </div>
      <div className="mx-side">
        <Club name={m.away.name} big />
        <small className="mx-tl">Away</small>
        {m.finished ? <Scorers m={m} side="away" /> : m.current_season && <span className="mx-tl"><TableLine t={m.away} /></span>}
      </div>
    </header>
  );
}

export default function MatchView({ m }) {
  const TABS = m.finished ? reportTabs : previewTabs;
  const [tab, setActiveTab] = useState(() => {
    const requested = new URLSearchParams(location.search).get("tab");
    return TABS.some(t => t.id === requested) ? requested : "overview";
  });
  const [playersVisited, setPlayersVisited] = useState(tab === "players");
  const setTab = id => {
    const url = new URL(location.href);
    if (id === "overview") url.searchParams.delete("tab");
    else url.searchParams.set("tab", id);
    history.replaceState(history.state, "", url);
    if (id === "players") setPlayersVisited(true);
    setActiveTab(id);
  };
  const base = useId();
  const refs = useRef({});
  // arrow keys move between tabs, as tab lists do
  const Body = m.finished ? Report : Upcoming;
  const onKey = e => {
    const i = TABS.findIndex(t => t.id === tab);
    const n = {ArrowRight:(i+1)%TABS.length, ArrowLeft:(i+TABS.length-1)%TABS.length,
      Home:0, End:TABS.length-1}[e.key];
    if (!Number.isInteger(n)) return;
    e.preventDefault();
    setTab(TABS[n].id);
    refs.current[TABS[n].id].focus();
  };
  return (
    <div className={m.finished ? "mx-panel report" : "mx-panel report upcoming"}>
      <Header m={m} />
          <div className="mx-tabs" role="tablist" aria-label="Match sections" onKeyDown={onKey}>
            {TABS.map(t => (
              <button key={t.id} ref={el => { refs.current[t.id] = el; }} role="tab" id={`${base}-${t.id}`} aria-selected={tab === t.id}
                aria-controls={`${base}-p`} tabIndex={tab === t.id ? 0 : -1} onClick={() => setTab(t.id)}>{t.label}</button>
            ))}
          </div>
          <div role="tabpanel" id={`${base}-p`} aria-labelledby={`${base}-${tab}`}>
            <h2 className="visually-hidden">{TABS.find(t => t.id === tab).label}</h2>
            <ErrorBoundary resetKey={tab}>
              <Body key={m.finished ? tab : "preview"} m={m} tab={tab} playersVisited={playersVisited} open={id => { setTab(id); refs.current[id].focus(); }} />
            </ErrorBoundary>
          </div>
    </div>
  );
}
