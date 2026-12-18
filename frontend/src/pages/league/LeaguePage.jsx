import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { EASE_OUT, skipMotion } from "../../helpers/motion.js";
import { ChevronLeft, RotateCw } from "lucide-react";
import { getJson } from "../../helpers/api.js";
import { navigate, onBack } from "../../helpers/nav.js";
import { useSlideTo } from "../../helpers/useSlideTo.js";
import Footer from "../../shared-components/Footer.jsx";
import LeagueTable from "./LeagueTable.jsx";
import { StatCards, StatList } from "./StatCards.jsx";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";

const TABS = [["table", "Table"], ["players", "Player stats"], ["teams", "Team stats"]];
const VIEWS = ["all", "home", "away", "last5"];

// answers stay for the visit, so going back to a tab, season or list shows it at once
const cache = new Map();

// loads a path once; while a new one loads, the last answer of the same kind (table, cards or list) stays on screen, marked stale
function useCached(path, kind = "") {
  const [attempt, setAttempt] = useState(0);
  const [, setTick] = useState(0);
  const [last, setLast] = useState(null);
  const hit = path ? cache.get(path) : null;
  if (hit?.status === "ready" && last?.data !== hit.data) setLast({ kind, data: hit.data });
  useEffect(() => {
    if (!path || cache.get(path)?.status === "ready") return;
    let live = true;
    getJson(path)
      .then(data => cache.set(path, { status: "ready", data }))
      .catch(err => cache.set(path, { status: err.message.endsWith("404") ? "missing" : "error" }))
      .finally(() => live && setTick(t => t + 1));
    return () => { live = false; };
  }, [path, attempt]);
  const retry = () => { cache.delete(path); setAttempt(a => a + 1); };
  if (hit) return { ...hit, retry };
  const keep = last?.kind === kind ? last.data : null;
  return { status: "loading", data: keep, stale: keep != null, retry };
}

function Problem({ text, onRetry }) {
  return (
    <div className="mx-panel mx-pad mx-wait">
      <p>{text}</p>
      {onRetry && <button className="retry" onClick={onRetry}><RotateCw size={16} aria-hidden="true" />Try again</button>}
    </div>
  );
}

// tabs as a row of buttons with one underline that slides to the chosen tab (same look as the player page seasons)
function Tabs({ tab, onPick }) {
  const [box, line] = useSlideTo(tab, 8, 3);
  return (
    <div className="pl-seasons lg-tabs" role="group" aria-label="Section" ref={box}>
      {TABS.map(([k, label]) => <button key={k} aria-pressed={k === tab} onClick={() => onPick(k)}>{label}</button>)}
      <span className="pl-seasons-line" ref={line} aria-hidden="true" />
    </div>
  );
}

// the league page, from /league?tab=table|players|teams&season=2026-27&view=all|home|away|last5&stat=goals
export default function LeaguePage() {
  const q = new URLSearchParams(location.search);
  const tab = TABS.some(([k]) => k === q.get("tab")) ? q.get("tab") : "table";
  const seasonsRes = useCached("/league/seasons");
  const seasons = seasonsRes.data?.seasons ?? [];
  const current = seasonsRes.data?.current;
  const season = seasons.includes(q.get("season")) ? q.get("season") : current;
  const view = VIEWS.includes(q.get("view")) ? q.get("view") : "all";
  const stat = tab !== "table" ? q.get("stat") : null;

  const path = !season ? null
    : tab === "table" ? `/table?season=${season}&view=${view}`
    : `/leaders/${tab}?season=${season}${stat ? `&stat=${encodeURIComponent(stat)}` : ""}`;
  const res = useCached(path, stat ? `${tab}:list` : tab);
  const results = useRef(null);
  const previous = useRef({ tab, view, stat });
  useLayoutEffect(() => {
    if (res.status !== "ready") return;
    const from = previous.current;
    previous.current = { tab, view, stat };
    if (skipMotion()) return;

    const filter = tab === "table" && from.tab === tab;
    const index = key => TABS.findIndex(([id]) => id === key);
    const delta = filter ? VIEWS.indexOf(view) - VIEWS.indexOf(from.view)
      : index(tab) - index(from.tab) || Number(Boolean(stat)) - Number(Boolean(from.stat));
    if (!delta) return;
    const target = filter ? results.current?.querySelector("tbody") : results.current;
    const transition = target?.animate?.([
      { opacity: 0.45, translate: `${Math.sign(delta) * (filter ? 6 : 12)}px` },
      { opacity: 1, translate: "0px" },
    ], { duration: filter ? 160 : 180, easing: EASE_OUT });
    return () => transition?.cancel();
  }, [tab, view, stat, res.status]);

  useEffect(() => { document.title = "Premier League · FotGenie"; return () => { document.title = "FotGenie · Premier League"; }; }, []);

  // filters replace the address (no history entry each click); opening a full list adds one, so Back returns to the cards
  const go = (changes, push = false) => {
    const next = new URLSearchParams(location.search);
    for (const [k, v] of Object.entries(changes)) {
      if (v == null) next.delete(k);
      else next.set(k, v);
    }
    const url = `/league?${next}`;
    if (push) { navigate(url); return; }
    history.replaceState(history.state, "", url);
    dispatchEvent(new Event("navigate"));
  };
  const listUrl = key => `/league?${new URLSearchParams({ tab, season, stat: key })}`;

  return (
    <>
      <main className="mx-page lg-page" id="main" aria-busy={res.status === "loading"}>
        <div className="mx-top">
          <a className="mx-back" href="/" onClick={onBack}><ChevronLeft size={16} strokeWidth={2.2} aria-hidden="true" />Back</a>
        </div>

        <section className="mx-panel lg-head">
          <div className="lg-title">
            <h1>Premier League</h1>
            {seasons.length > 0 && (
              <label className="lg-season">
                <span className="visually-hidden">Season</span>
                <select value={season} onChange={e => go({ season: e.target.value === current ? null : e.target.value, stat: null })}>
                  {seasons.map(x => <option key={x} value={x}>{x}</option>)}
                </select>
              </label>
            )}
          </div>
          <Tabs tab={tab} onPick={k => go({ tab: k === "table" ? null : k, stat: null, view: null })} />
        </section>

        {seasonsRes.status === "error" && <Problem text="Couldn't load the league. Please try again in a moment." onRetry={seasonsRes.retry} />}
        {res.status === "error" && <Problem text="Couldn't load this. Please try again in a moment." onRetry={res.retry} />}
        {res.status === "missing" && <Problem text={stat ? "There's no list for that stat this season." : "Nothing to show for this season."} />}
        {res.status === "loading" && !res.data && <div className="mx-panel mx-pad mx-wait"><span className="mx-muted">Loading…</span></div>}

        {res.data && (
          <div ref={results} className={res.stale ? "pl-stale" : undefined}>
            <ErrorBoundary panel resetKey={`${tab}|${season}|${view}|${stat}`}>
            {tab === "table" && (
              <LeagueTable rows={res.data} season={season} current={season === current} view={view}
                onView={v => go({ view: v === "all" ? null : v })} />
            )}
            {tab !== "table" && !stat && <StatCards kind={tab} data={res.data} listUrl={listUrl} />}
            {tab !== "table" && stat && res.data.cards?.rows && (
              <StatList kind={tab} card={res.data.cards} backUrl={`/league?${new URLSearchParams({ tab, season })}`} />
            )}
            </ErrorBoundary>
          </div>
        )}
      </main>
      <Footer />
    </>
  );
}
