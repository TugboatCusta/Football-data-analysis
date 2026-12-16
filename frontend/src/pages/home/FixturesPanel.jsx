import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ChartLine, ChevronLeft, ChevronRight, ChevronsRight } from "lucide-react";
import { dayKey, kickTime, longDay, shortDay, tzLabel } from "../../helpers/time.js";
import { EASE_OUT, reducedMotion } from "../../helpers/motion.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

// ?gw=12 in the address opens that gameweek
const gwFromUrl = (gameweeks, nextGw) => {
  const n = Number(new URLSearchParams(location.search).get("gw"));
  return n >= 1 && n <= nextGw && gameweeks[n] ? n : nextGw;
};

// one gameweek at a time, with arrows back through past results
export default function FixturesPanel({ gameweeks, nextGw }) {
  const [gw, setGw] = useState(() => gwFromUrl(gameweeks, nextGw));
  const list = useRef(null);
  const body = useRef(null);
  const heading = useRef(null);
  const move = useRef(null); // pending slide-in: direction and the height to animate from

  // arrows move one gameweek at a time; a blank gameweek (no matches) is shown as empty, not skipped
  const go = (n, dir) => {
    if (n < 1 || n > nextGw || !gameweeks[n] || n === gw) return;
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

  // keep the address in step so a past gameweek can be linked
  useEffect(() => {
    const url = new URL(location.href);
    if (gw === nextGw) url.searchParams.delete("gw"); else url.searchParams.set("gw", gw);
    history.replaceState(null, "", url);
  }, [gw, nextGw]);

  const back = () => { go(nextGw, "right"); heading.current.focus(); };

  const matches = gameweeks[gw];
  const first = matches.length ? shortDay(matches[0].kickoff) : null, last = matches.length ? shortDay(matches.at(-1).kickoff) : null;
  const dates = !matches.length ? "No matches" : first === last ? first : `${first} – ${last}`;
  const played = matches.every(m => m.finished);
  const days = {};
  matches.forEach(m => (days[dayKey(m.kickoff)] ??= []).push(m));

  // aria-disabled rather than disabled, so a focused arrow keeps focus at the first or last week
  const arrow = (n, dir, label, Icon) => (
    <button className="arrow" aria-label={label} aria-disabled={n < 1 || n > nextGw} onClick={() => go(n, dir)}>
      <Icon size={18} strokeWidth={2.2} aria-hidden="true" />
    </button>
  );

  return (
    <section className="panel">
      <div className="gw-nav">
        {arrow(gw - 1, "left", "Previous gameweek", ChevronLeft)}
        <div className="gw-title">
          <h2 ref={heading} tabIndex={-1}>{gw === nextGw ? "Upcoming fixtures" : "Results"}</h2>
          <span aria-live="polite">Gameweek {gw} · {dates}{played ? "" : ` · times in ${tzLabel}`}</span>
          {gw !== nextGw && (
            <button className="gw-back" onClick={back}>Back to upcoming<ChevronsRight size={14} strokeWidth={2.2} aria-hidden="true" /></button>
          )}
        </div>
        {arrow(gw + 1, "right", "Next gameweek", ChevronRight)}
      </div>
      <div className="gw-body" ref={body}>
        <div ref={list}>
          {!matches.length && <p className="panel-msg gw-empty">No Premier League matches this gameweek.</p>}
          {Object.entries(days).map(([key, ds]) => (
            <div key={key}>
              <h3 className="day">{longDay(ds[0].kickoff)}</h3>
              {ds.map(m => (
                <div className="fx" key={m.home_team + m.away_team}>
                  <span className="h"><span className="name">{m.home_team}</span><ClubBadge team={m.home_team} /></span>
                  {/* the score only shows once the match is finished; until then the kick-off time */}
                  <span className={`mid${m.finished ? " score" : ""}`}>{m.finished ? `${m.home_goals}–${m.away_goals}` : kickTime(m.kickoff)}</span>
                  <span className="a"><ClubBadge team={m.away_team} /><span className="name">{m.away_team}</span></span>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
      {!played && (
        <div className="pred"><ChartLine size={18} aria-hidden="true" />Home, draw and away chances from the match model will show on each fixture once it's trained.</div>
      )}
    </section>
  );
}
