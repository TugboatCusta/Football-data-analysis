import { useEffect, useState } from "react";

// There are no live scores, so a match counts as live for two hours from kick-off.
// After that it waits for its result until the next data update marks it finished.
const HOUR = 36e5;
export const MATCH_MS = 2 * HOUR;
// kick-offs closer together than this belong to the same matchday, whatever the visitor's time zone
const SAME_DAY = 8 * HOUR;

// "finished", "tbc", "upcoming", "live" or "waiting"
export function matchPhase(m, now) {
  if (m.finished) return "finished";
  const start = Date.parse(m.kickoff);
  if (Number.isNaN(start)) return "tbc";
  return now < start ? "upcoming" : now < start + MATCH_MS ? "live" : "waiting";
}

// What the home banner should say now, from kick-off times across the whole season.
// mode: "live" (a matchday has begun and isn't over), "next" (counting down) or "waiting" (nothing left with a date)
export function matchday(gameweeks, now) {
  const all = Object.entries(gameweeks)
    .flatMap(([gw, list]) => list.map(m => ({ ...m, gw: Number(gw), start: Date.parse(m.kickoff), phase: matchPhase(m, now) })))
    .filter(m => !Number.isNaN(m.start))
    .sort((a, b) => a.start - b.start);
  const live = all.filter(m => m.phase === "live");
  const waiting = all.filter(m => m.phase === "waiting");
  const upcoming = all.filter(m => m.phase === "upcoming");
  const next = upcoming.filter(m => m.start === upcoming[0].start);
  const last = all.findLast(m => m.start <= now);
  // a break between two kick-offs on one matchday is still part of it
  const between = !live.length && last && next.length > 0 && next[0].start - last.start < SAME_DAY;
  const mode = live.length || between ? "live" : next.length ? "next" : "waiting";
  const gw = (live[0] ?? next[0] ?? last)?.gw;
  return { mode, gw, live, waiting, next, continues: all.some(m => m.gw === gw && m.start <= now) };
}

// Development only: /?preview=2026-12-19T12:29:50Z starts the clock at that time, to watch the banner change.
// Vite removes this from the built site.
const preview = import.meta.env?.DEV ? Date.parse(new URLSearchParams(location.search).get("preview")) : NaN;
const shift = Number.isNaN(preview) ? 0 : preview - Date.now();
const clock = () => Date.now() + shift;

// The current time, updated every second while something counts down and otherwise every 15 seconds.
// Updates land on whole seconds of the clock, so everything on the page changes together at kick-off.
// Also updates when the tab is shown again, since browsers slow timers in hidden tabs.
export function useNow(ticking) {
  const [now, setNow] = useState(clock);
  useEffect(() => {
    const step = ticking ? 1000 : 15000;
    let timer;
    const update = () => {
      clearTimeout(timer);
      setNow(clock());
      wait();
    };
    const wait = () => { timer = setTimeout(update, step - clock() % step); };
    wait();
    document.addEventListener("visibilitychange", update);
    return () => { clearTimeout(timer); document.removeEventListener("visibilitychange", update); };
  }, [ticking]);
  return now;
}
