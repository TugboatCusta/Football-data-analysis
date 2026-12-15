import { useLayoutEffect, useRef, useState } from "react";
import { ChartLine, ChevronLeft, ChevronRight, ChevronsRight } from "lucide-react";
import { dayKey, kickTime, longDay, reducedMotion, shortDay, tzLabel } from "../../helpers/time.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

const EASE_OUT = "cubic-bezier(.16,1,.3,1)";

// one gameweek at a time, with arrows back through past results
export default function FixturesPanel({ gameweeks, nextGw, style }) {
  const [gw, setGw] = useState(nextGw);       // the week the header shows
  const [shown, setShown] = useState(nextGw); // the week the list shows (lags behind during the fade out)
  const [swaps, setSwaps] = useState(0);      // counts list swaps so the slide-in runs even when the week ends up unchanged
  const list = useRef(null);
  const body = useRef(null);
  const title = useRef(null);
  const move = useRef(null); // pending slide-in: direction, start height and the fade-out to cancel
  const token = useRef(0);

  // arrows move one gameweek at a time; a blank gameweek (no matches) is shown as empty, not skipped
  const go = (n, dir) => {
    if (n < 1 || n > nextGw || !gameweeks[n] || n === gw) return;
    setGw(n);
    if (reducedMotion()) { setShown(n); return; }

    // the old list fades out first, then the new one slides in
    const t = ++token.current, s = dir === "right" ? 1 : -1;
    title.current.animate([{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }], { duration: 320, easing: "ease-out" });
    list.current.getAnimations().forEach(a => a.cancel());
    const out = list.current.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: `translateX(${-s * 24}px)` }], { duration: 160, easing: "cubic-bezier(.4,0,1,1)", fill: "forwards" });
    out.onfinish = () => {
      if (t !== token.current) return; // a newer click took over
      move.current = { s, h0: body.current.offsetHeight, out };
      setShown(n);
      setSwaps(c => c + 1);
    };
  };

  // runs after the new week renders, before paint, so the old list never flashes back
  useLayoutEffect(() => {
    const m = move.current;
    if (!m) return;
    move.current = null;
    m.out.cancel();
    list.current.animate([{ opacity: 0, transform: `translateX(${m.s * 48}px)` }, { opacity: 1, transform: "none" }], { duration: 420, easing: EASE_OUT, fill: "backwards" });
    body.current.animate([{ height: `${m.h0}px` }, { height: `${body.current.offsetHeight}px` }], { duration: 420, easing: EASE_OUT });
  }, [swaps]);

  const head = gameweeks[gw];
  const first = head.length ? shortDay(head[0].kickoff) : null, last = head.length ? shortDay(head.at(-1).kickoff) : null;
  const dates = !head.length ? "No matches" : first === last ? first : `${first} – ${last}`;
  const headPlayed = head.every(m => m.finished);

  const matches = gameweeks[shown];
  const played = matches.every(m => m.finished);
  const days = {};
  matches.forEach(m => (days[dayKey(m.kickoff)] ??= []).push(m));

  return (
    <section className="panel" style={style}>
      <div className="gw-nav">
        <button className="arrow" aria-label="Previous gameweek" disabled={gw <= 1} onClick={() => go(gw - 1, "left")}><ChevronLeft size={18} strokeWidth={2.2} /></button>
        <div className="gw-title" ref={title} aria-live="polite">
          <h2>{gw === nextGw ? "Upcoming fixtures" : "Results"}</h2>
          <span>Gameweek {gw} · {dates}{headPlayed ? "" : ` · times in ${tzLabel}`}</span>
          {gw !== nextGw && (
            <button className="gw-back" onClick={() => go(nextGw, "right")}>Back to upcoming<ChevronsRight size={14} strokeWidth={2.2} aria-hidden="true" /></button>
          )}
        </div>
        <button className="arrow" aria-label="Next gameweek" disabled={gw >= nextGw} onClick={() => go(gw + 1, "right")}><ChevronRight size={18} strokeWidth={2.2} /></button>
      </div>
      <div className="gw-body" ref={body}>
        <div ref={list}>
          {!matches.length && <p className="panel-msg gw-empty">No Premier League matches this gameweek.</p>}
          {Object.entries(days).map(([key, ds]) => (
            <div key={key}>
              <h3 className="day">{longDay(ds[0].kickoff)}</h3>
              {ds.map(m => (
                <a className="fx" href="#" key={m.home_team + m.away_team}>
                  <span className="h"><span className="name">{m.home_team}</span><ClubBadge team={m.home_team} /></span>
                  {/* the score only shows once the match is finished; until then the kick-off time */}
                  <span className={`mid${m.finished ? " score" : ""}`}>{m.finished ? `${m.home_goals} - ${m.away_goals}` : kickTime(m.kickoff)}</span>
                  <span className="a"><ClubBadge team={m.away_team} /><span className="name">{m.away_team}</span></span>
                </a>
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
