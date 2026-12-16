import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChartLine, ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";
import { dayKey, kickTime, longDay, shortDay, tzLabel } from "../../helpers/time.js";
import { EASE_OUT, reducedMotion } from "../../helpers/motion.js";
import { getJson } from "../../helpers/api.js";
import { matchUrl, onLink } from "../../helpers/nav.js";
import FixtureTeam from "./FixtureTeam.jsx";
import FixturePrediction from "./FixturePrediction.jsx";
import GenieInfo from "./GenieInfo.jsx";

function ResultBadge({ team, scored, conceded }) {
  if (scored == null || conceded == null) return null;
  const result = scored > conceded ? "Won" : scored < conceded ? "Lost" : "Drew";
  return (
    <span className="ch fx-result">
      <span className="visually-hidden">{team} {result.toLowerCase()}</span>
      <b aria-hidden="true" className={result[0]}>{result[0]}</b>
    </span>
  );
}

// ?gw=12 in the address opens that gameweek
const gwFromUrl = (gameweeks, nextGw) => {
  const n = Number(new URLSearchParams(location.search).get("gw"));
  return gameweeks[n] ? n : nextGw;
};

// one gameweek at a time, with arrows back through past results and on to future fixtures
export default function FixturesPanel({ gameweeks, nextGw }) {
  const [gw, setGw] = useState(() => gwFromUrl(gameweeks, nextGw));
  // the Genie's chances, fetched a gameweek at a time and kept; null means none for that week
  const [chancesByGw, setChancesByGw] = useState({});
  const asked = useRef(new Set()); // gameweeks already requested, so each is fetched once
  const list = useRef(null);
  const body = useRef(null);
  const heading = useRef(null);
  const move = useRef(null); // pending slide-in: direction and the height to animate from

  // arrows move one gameweek at a time; a blank gameweek (no matches) is shown as empty, not skipped
  const go = (n, dir) => {
    if (!gameweeks[n] || n === gw) return;
    // read the height now, mid-animation if a previous swap is still running
    if (!reducedMotion()) move.current = { s: dir === "right" ? 1 : -1, h0: body.current.offsetHeight };
    setGw(n);
  };

  // the new week slides in from the side it came from, before paint so nothing flashes
  useLayoutEffect(() => {
    const m = move.current;
    if (!m) return;
    move.current = null;
    list.current.getAnimations().forEach(a => a.cancel());
    body.current.getAnimations().forEach(a => a.cancel());
    list.current.animate([{ opacity: 0, transform: `translateX(${m.s * 12}px)` }, { opacity: 1, transform: "none" }], { duration: 220, easing: EASE_OUT });
    body.current.animate([{ height: `${m.h0}px` }, { height: `${body.current.offsetHeight}px` }], { duration: 220, easing: EASE_OUT });
  }, [gw]);

  // load the Genie's chances for this gameweek and the next, so moving forward finds them ready;
  // a week with nothing left to play needs none, and a failed load just shows the fixtures without them
  useEffect(() => {
    [gw, gw + 1].forEach(n => {
      if (!gameweeks[n]?.some(m => !m.finished) || asked.current.has(n)) return;
      asked.current.add(n);
      getJson(`/predictions?gameweek=${n}`)
        .then(data => setChancesByGw(c => ({ ...c, [n]: data })))
        .catch(() => setChancesByGw(c => ({ ...c, [n]: null })));
    });
  }, [gw, gameweeks]);

  // keep the address in step so a past gameweek can be linked
  useEffect(() => {
    const url = new URL(location.href);
    if (gw === nextGw) url.searchParams.delete("gw"); else url.searchParams.set("gw", gw);
    history.replaceState(history.state, "", url);
  }, [gw, nextGw]);

  const ahead = gw > nextGw;
  const back = () => { go(nextGw, ahead ? "left" : "right"); heading.current.focus(); };
  const matches = gameweeks[gw] ?? [];
  const dated = matches.filter(m => m.kickoff);
  const first = shortDay(dated[0]?.kickoff), last = shortDay(dated.at(-1)?.kickoff);
  const dates = !matches.length ? "No matches" : first === last ? first : `${first} – ${last}`;
  const played = matches.every(m => m.finished);
  const title = matches.length && played ? "Results" : gw === nextGw ? "Upcoming fixtures" : "Fixtures";
  const days = {};
  matches.forEach(m => (days[dayKey(m.kickoff)] ??= []).push(m));
  // the model's chances for a match not yet played, keyed by home and away team
  const chances = {};
  const predictions = chancesByGw[gw];
  predictions?.predictions.forEach(p => { chances[p.home_team + "|" + p.away_team] = p; });
  const chanceFor = m => (m.finished ? null : chances[m.home_team + "|" + m.away_team]);
  const anyChances = matches.some(chanceFor);

  // aria-disabled rather than disabled, so a focused arrow keeps focus at the first or last week
  const arrow = (n, dir, label, Icon) => (
    <button className="arrow" aria-label={label} aria-disabled={!gameweeks[n]} onClick={() => go(n, dir)}>
      <Icon size={18} strokeWidth={2.2} aria-hidden="true" />
    </button>
  );

  return (
    <section className="panel">
      <div className="gw-nav">
        {arrow(gw - 1, "left", "Previous gameweek", ChevronLeft)}
        <div className="gw-title">
          <h2 ref={heading} tabIndex={-1}>{title}</h2>
          <span aria-live="polite">Gameweek {gw} · {dates}{played ? "" : ` · times in ${tzLabel}`}</span>
          {gw !== nextGw && (
            <button className="gw-back" onClick={back}>
              {ahead && <ChevronsLeft size={14} strokeWidth={2.2} aria-hidden="true" />}Back to GW {nextGw}{!ahead && <ChevronsRight size={14} strokeWidth={2.2} aria-hidden="true" />}
            </button>
          )}
        </div>
        {arrow(gw + 1, "right", "Next gameweek", ChevronRight)}
      </div>
      <div className="gw-body" ref={body}>
        <div ref={list}>
          {/* labels the columns once, instead of on every row: the Genie over the chances, home and away over the teams */}
          {matches.length > 0 && (
            <div className="genie-h">
              {anyChances && <GenieInfo trainedUpTo={predictions.trained_up_to} />}
              <span className="gh-h" aria-hidden="true">Home</span>
              <span className="gh-a" aria-hidden="true">Away</span>
            </div>
          )}
          {!matches.length && <p className="panel-msg gw-empty">No Premier League matches this gameweek.</p>}
          {Object.entries(days).map(([key, ds]) => (
            <div key={key}>
              <h3 className="day">{longDay(ds[0].kickoff)}</h3>
              {ds.map(m => chanceFor(m) ? (
                <FixturePrediction key={m.home_team + m.away_team} m={m} p={chanceFor(m)} time={kickTime(m.kickoff)} />
              ) : (
                <div className="fx fx-exp" key={m.home_team + m.away_team}>
                  <span className="h">
                    {m.finished && <ResultBadge team={m.home_team} scored={m.home_goals} conceded={m.away_goals} />}
                    <FixtureTeam team={m.home_team} home />
                  </span>
                  {/* the score only shows once the match is finished; until then the kick-off time */}
                  <a className={`mid fx-time${m.finished ? " score" : ""}`} href={matchUrl(m.home_team, m.away_team)} onClick={onLink}
                    aria-label={`Match page, ${m.home_team} ${m.finished ? `${m.home_goals}, ${m.away_team} ${m.away_goals}` : `v ${m.away_team}`}`}>
                    {m.finished ? `${m.home_goals}–${m.away_goals}` : kickTime(m.kickoff)}
                  </a>
                  <span className="a">
                    <FixtureTeam team={m.away_team} />
                    {m.finished && <ResultBadge team={m.away_team} scored={m.away_goals} conceded={m.home_goals} />}
                  </span>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
      {!played && !anyChances && (
        <div className="pred" role="status"><ChartLine size={18} aria-hidden="true" />
          {predictions === undefined ? "Loading predictions…" : "Predictions are unavailable for this gameweek."}
        </div>
      )}
    </section>
  );
}
