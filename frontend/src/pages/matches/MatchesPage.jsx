import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight, Sparkles } from "lucide-react";
import usePredictions from "../../helpers/usePredictions.js";
import { getJson } from "../../helpers/api.js";
import { teamUrl, onLink } from "../../helpers/nav.js";
import { dayKey, longDay, tzLabel } from "../../helpers/time.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import Footer from "../../shared-components/Footer.jsx";
import MatchPreview, { Chances, Score } from "./MatchPreview.jsx";
import "./matches.css";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";

const size = 5;
const modes = ["date", "round", "team"];
const compact = matchMedia("(max-width:980px)");
function subscribe(callback) {
  compact.addEventListener("change", callback);
  return () => compact.removeEventListener("change", callback);
}

function Arrow({ label, left, onClick, disabled }) {
  const Icon = left ? ChevronLeft : ChevronRight;
  return <button className="mh-circle" aria-label={label} disabled={disabled} onClick={onClick}>
    <Icon size={18} aria-hidden />
  </button>;
}

function schedule(fixtures) {
  const rounds = Object.keys(fixtures.gameweeks);
  const all = rounds.flatMap(round => fixtures.gameweeks[round].map(m => ({
    ...m, round, day: dayKey(m.kickoff),
  }))).sort((a,b) => (a.kickoff || "z").localeCompare(b.kickoff || "z"));
  const days = [...new Set(all.filter(m => m.kickoff).map(m => m.day))];
  const teams = [...new Set(all.flatMap(m => [m.home_team, m.away_team]))].sort();
  const first = all.find(m => m.round === String(fixtures.next_gameweek) && m.kickoff) ??
    all.find(m => !m.finished && m.kickoff) ?? all.findLast(m => m.kickoff) ?? all[0];
  return { all, rounds, days, teams, first };
}

function initialView({ days, rounds, teams, first, all }) {
  const params = new URLSearchParams(location.search);
  const requested = params.get("mode");
  const mode = modes.includes(requested) && (requested !== "date" || days.length)
    ? requested : days.length ? "date" : "round";
  const team = teams.includes(params.get("team")) ? params.get("team") : teams[0];
  const date = params.get("date");
  const day = date && date >= days[0] && date <= days.at(-1) && /^\d{4}-\d\d-\d\d$/.test(date)
    && dayKey(date + "T12:00:00") === date ? date : first.day;
  const round = rounds.includes(params.get("round")) ? params.get("round") : first.round;
  const start = Number(params.get("start"));
  const count = all.filter(m => m.home_team === team || m.away_team === team).length;
  return {
    mode, team,
    day: mode === "round" ? all.find(m => m.round === round && m.kickoff)?.day ?? day : day,
    round: mode === "date" ? all.find(m => m.day === day)?.round ?? round : round,
    start: mode === "team" && params.has("start") && Number.isInteger(start) && start > -size && start < count
      ? start : null,
    selected: history.state?.matches?.selected,
    open: history.state?.matches?.open,
  };
}

function FixtureClub({ team, home }) {
  return <a href={teamUrl(team)} onClick={onLink} className={home ? "mh-club mh-home" : "mh-club"}>
    <ClubBadge team={team} />
    <span>{team}<small>{home ? "Home" : "Away"}</small></span>
  </a>;
}

function Browser({ data, table }) {
  const {all, rounds, teams, days} = data;
  const mobile = useSyncExternalStore(subscribe, () => compact.matches);
  const [view, setView] = useState(() => initialView(data));
  useEffect(() => {
    function restore() {
      if (location.pathname === "/matches") setView(initialView(data));
    }
    addEventListener("popstate", restore);
    addEventListener("navigate", restore);
    return () => {
      removeEventListener("popstate", restore);
      removeEventListener("navigate", restore);
    };
  }, [data]);
  function change(patch) {
    const next = {...view, selected: null, open: false, ...patch};
    const params = new URLSearchParams({mode: next.mode});
    params.set(next.mode, next.mode === "date" ? next.day : next[next.mode]);
    if (next.mode === "team" && next.start != null) params.set("start", next.start);
    const matches = {selected: next.selected, open: next.open};
    history.replaceState({...history.state, matches}, "", "/matches?" + params);
    setView(next);
  }
  const { mode, day, round, team } = view;
  const anchor = useRef(null);
  function selectFixture(button, index, active) {
    if (mobile && !active) {
      // Record the row before a taller preview above it starts closing.
      const row = button.closest(".mh-row");
      anchor.current = { row, top: row.offsetTop };
    }
    change({selected: index, open: mobile && !active});
  }

  useLayoutEffect(() => {
    const target = anchor.current;
    anchor.current = null;
    if (!target || !mobile) return;
    const { row } = target;
    // Offset only the layout change, leaving manual scrolling alone.
    function compensate() {
      const top = row.offsetTop;
      const delta = top - target.top;
      target.top = top;
      if (delta) window.scrollBy({top: delta, behavior: "instant"});
    }
    compensate();
    const observer = new ResizeObserver(entries => {
      compensate();
      for (const entry of entries) {
        if (!entry.contentRect.height) observer.unobserve(entry.target);
      }
    });
    for (const panel of row.closest("section").querySelectorAll(".mh-inline")) {
      if (panel.compareDocumentPosition(row) & Node.DOCUMENT_POSITION_FOLLOWING && panel.offsetHeight) {
        observer.observe(panel);
      }
    }
    return () => observer.disconnect();
  }, [mobile, view]);
  const byTeam = mode === "team", byDate = mode === "date";
  const season = all.filter(m => m.home_team === team || m.away_team === team);
  const upcoming = season.find(m => !m.finished);
  const target = upcoming ? season.indexOf(upcoming) : season.length - 1;
  // Keep the next match near the middle. Edge pages can be shorter to avoid repeats.
  const start = view.start ?? Math.max(0, Math.min(target - 2, season.length - size));
  const offset = Math.max(0, start);
  const games = byTeam ? season.slice(offset, start + size) :
    all.filter(m => byDate ? m.day === day : m.round === round);
  const selected = view.selected ?? (byTeam && view.start == null ? target - offset : 0);
  const { cache, failed, retry } = usePredictions(games.filter(m => !m.finished).map(m => m.round));
  const predictions = games.map(m => m.finished ? null : cache[m.round]?.predictions.find(p =>
    p.home_team === m.home_team && p.away_team === m.away_team));
  const showOdds = predictions.some(Boolean);
  const date = day === "undated" ? null : day + "T12:00:00";
  const previous = byDate ? days.findLast(d => d < day) : rounds[rounds.indexOf(round) - 1];
  const next = byDate ? days.find(d => d > day) : rounds[rounds.indexOf(round) + 1];
  function jump(value) {
    if (!value) return;
    if (byDate) change({day: value, round: all.find(m => m.day === value)?.round ?? round});
    else change({round: value, day: all.find(m => m.round === value && m.kickoff)?.day ?? day});
  }
  const filterKey = byTeam ? team + ":" + start : byDate ? day : "round:" + round;
  return <>
    <section className="mh-chooser" aria-label="Browse matches">
      <div className="mh-modes" role="group" aria-label="Group matches" style={{"--index": modes.indexOf(mode)}}>
        {modes.map(name =>
          <button key={name} aria-pressed={mode === name} disabled={name === "date" && !days.length}
            onClick={() => name !== mode && change({mode: name, start: null})}>By {name}</button>)}
        <div className="mh-activeMode" aria-hidden="true">
          {modes.map(name => <span key={name}>By {name}</span>)}
        </div>
      </div>
      {byTeam ? <div className="mh-control" key="team">
        <ClubBadge team={team} key={team} />
        <select className="mh-teamPicker" aria-label="Choose team" value={team}
          onChange={e => change({team: e.target.value, start: null})}>
          {teams.map(t => <option key={t}>{t}</option>)}
        </select>
      </div> : <div className="mh-control" key={mode}>
        <Arrow left label={byDate ? "Previous match date" : "Previous round"} disabled={!previous} onClick={() => jump(previous)} />
        {byDate ? <label className="mh-filter">
          <CalendarDays size={16} aria-hidden />
          {new Date(date).toLocaleDateString("en-GB", {weekday:"short", day:"numeric", month:"short", year:"numeric"})}
          <input aria-label="Choose match date" type="date" min={days[0]} max={days.at(-1)}
            value={day} onChange={e => jump(e.target.value)} />
        </label> : <select aria-label="Choose round" value={round} onChange={e => jump(e.target.value)}>
          {rounds.map(n => <option key={n} value={n}>Gameweek {n}</option>)}
        </select>}
        <Arrow label={byDate ? "Next match date" : "Next round"} disabled={!next} onClick={() => jump(next)} />
      </div>}
    </section>
    <div className="mh-grid">
      <section className={"mh-box" + (byTeam ? " mh-teamList" : "")}>
        <div className="mh-heading">
          <h2 aria-live="polite">{byDate ? longDay(date) : byTeam ? team : "Gameweek " + round}</h2>
          {byTeam ? <div className="mh-pager">
            <Arrow left label="Earlier matches" disabled={start <= 0} onClick={() => change({start: start - size})} />
            <span className="mh-small" role="status">{offset + 1}–{offset + games.length} of {season.length}</span>
            <Arrow label="Later matches" disabled={start + size >= season.length} onClick={() => change({start: start + size})} />
          </div> : <span className="mh-small">{games.length} {games.length === 1 ? "match" : "matches"}</span>}
        </div>
        {failed.length > 0 && <div className="pred" role="status">
          Couldn’t load predictions for {failed.length === 1 ? "gameweek" : "gameweeks"} {failed.join(", ")}.
          <button className="retry" onClick={retry}>Retry</button>
        </div>}
        {showOdds && <div className="mh-legend">
          <span><Sparkles size={17} aria-hidden />Genie chances · {tzLabel}</span>
          <span>Home · Draw · Away</span>
        </div>}
        {!games.length && <p className="mh-empty">No matches for this selection. Try another date or team.</p>}
        <div className="mh-fixtures" key={filterKey}>
          {games.map((m, i) => {
            const active = selected === i && (!mobile || !!view.open);
            return <div className="mh-match" key={m.home_team + "|" + m.away_team}>
              {!byDate && m.day !== games[i-1]?.day && <div className="mh-date">
                {longDay(m.kickoff)}
                <span className={m === upcoming && byTeam ? "mh-upNext" : ""}>
                  {byTeam ? (m === upcoming ? "Next match" : "GW " + m.round) : m.finished ? "Results" : tzLabel}
                </span>
              </div>}
              <div className="mh-row" data-active={active}>
                <FixtureClub team={m.home_team} home />
                <button className="mh-ko" aria-pressed={active} aria-expanded={mobile ? active : undefined}
                  onClick={e => selectFixture(e.currentTarget, i, active)}>
                  <span className="visually-hidden">{m.home_team} v {m.away_team}, </span>
                  <Score match={m} />{m.finished && <small>FT</small>}
                </button>
                <FixtureClub team={m.away_team} />
                {predictions[i] && <span className="mh-split"><Chances prediction={predictions[i]} /></span>}
                <ChevronRight size={18} aria-hidden />
              </div>
              {mobile && <div className="mh-inline" inert={!active}>
                <div><ErrorBoundary label="match preview"><MatchPreview match={m} table={table} prediction={predictions[i]} /></ErrorBoundary></div>
              </div>}
            </div>;
          })}
        </div>
      </section>
      <aside>
        {!mobile && games[selected] && <ErrorBoundary panel label="match preview" key={filterKey + "|" + selected}>
          <MatchPreview match={games[selected]} table={table} prediction={predictions[selected]} /></ErrorBoundary>}
        <details className="mh-box">
          <summary>How the Genie works <ChevronDown size={16} aria-hidden /></summary>
          <p>The Genie estimates home win, draw and away win chances using past results, team form and Elo ratings. Green marks the most likely outcome. The three percentages are rounded together to total 100%.</p>
        </details>
      </aside>
    </div>
  </>;
}

export default function MatchesPage() {
  const [fixtures, setFixtures] = useState(null);
  const [table, setTable] = useState([]);
  const [season, setSeason] = useState("");
  const [attempt, setAttempt] = useState(0);
  const data = useMemo(() => fixtures && schedule(fixtures), [fixtures]);

  useEffect(() => {
    document.title = "Matches · FotGenie";
    const controller = new AbortController();
    const {signal} = controller;
    getJson("/fixtures", signal).then(setFixtures).catch(() => {
      if (!signal.aborted) setFixtures(false);
    });
    getJson("/table", signal).then(setTable).catch(() => {});
    getJson("/league/seasons", signal).then(r => setSeason(r.current.replace("-", "/"))).catch(() => {});
    return () => {
      controller.abort();
      document.title = "FotGenie · Premier League";
    };
  }, [attempt]);

  return <>
    <main id="main" className="matches-hub" aria-busy={fixtures === null}>
      <div className="mh-bar"><h1>Matches</h1><p>Premier League{season && " · " + season}</p></div>
      {fixtures === null && <p className="mh-empty">Loading matches…</p>}
      {fixtures === false && <div className="mh-empty">
        Couldn’t load fixtures. <button className="retry" onClick={() => { setFixtures(null); setAttempt(a => a + 1); }}>Try again</button>
      </div>}
      {data && (data.first ? <Browser data={data} table={table} /> : <p className="mh-empty">No fixtures available yet.</p>)}
    </main>
    <Footer>Times in {tzLabel}</Footer>
  </>;
}
