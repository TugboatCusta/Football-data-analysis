import { useEffect, useRef, useState } from "react";
import { ChevronLeft, RotateCw } from "lucide-react";
import { getJson } from "../../helpers/api.js";
import { onBack } from "../../helpers/nav.js";
import Footer from "../../shared-components/Footer.jsx";
import { Career, Header, MatchLog, Percentiles, SeasonPicker, Summary } from "./PlayerParts.jsx";
import ValueChart from "./ValueChart.jsx";
import ValueCard from "./ValueCard.jsx";
import ValueBreakdown from "./ValueBreakdown.jsx";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";

// loads one thing from the API; status is "loading", "error", "missing" or "ready".
// the answer remembers which request it belongs to, so a new path or a retry reads as loading straight away;
// while loading, the previous answer's data stays available so the page can keep showing it
function useApi(path) {
  const [answer, setAnswer] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const key = `${path}#${attempt}`;
  useEffect(() => {
    if (!path) return;
    const abort = new AbortController();
    getJson(path, abort.signal)
      .then(data => setAnswer({ key, status: "ready", data }))
      .catch(err => { if (!abort.signal.aborted) setAnswer({ key, status: err.message.endsWith("404") ? "missing" : "error" }); });
    return () => abort.abort();
  }, [path, key]);
  return [answer?.key === key ? answer : { status: "loading", data: answer?.data }, () => setAttempt(a => a + 1)];
}

// every season of one player, loaded once and kept: the picked season first, then the others in the background,
// so switching tabs swaps the page in the same frame instead of waiting on the API
function useSeasons(id, seasons, season) {
  const [cache, setCache] = useState({});
  const [attempt, setAttempt] = useState(0);
  // seasons already loaded; a ref so a new pick restarts the loop without refetching them
  const loaded = useRef(new Set());
  const list = seasons.join(",");
  useEffect(() => {
    if (!season) return;
    const abort = new AbortController();
    const order = [season, ...list.split(",").filter(x => x && x !== season)];
    (async () => {
      for (const one of order) {
        if (abort.signal.aborted) return;
        if (loaded.current.has(one)) continue;
        try {
          const data = await getJson(`/player/season?id=${encodeURIComponent(id)}&season=${one}`, abort.signal);
          loaded.current.add(one);
          setCache(c => ({ ...c, [one]: { status: "ready", data } }));
        } catch {
          if (abort.signal.aborted) return;
          // only the season on screen reports a failure; a background miss is retried when picked
          if (one === season) setCache(c => ({ ...c, [one]: { status: "error" } }));
          if (one === season) return;
        }
      }
    })();
    return () => abort.abort();
  }, [id, list, season, attempt]);
  // the last season that was on screen, so a slow first load keeps showing it (dimmed) instead of blanking
  const [shown, setShown] = useState(season);
  if (cache[season]?.status === "ready" && shown !== season) setShown(season);
  const retry = () => { setCache(c => ({ ...c, [season]: undefined })); setAttempt(a => a + 1); };
  return [cache[season] ?? { status: "loading", data: cache[shown]?.data }, retry];
}

function Problem({ text, onRetry }) {
  return (
    <div className="mx-panel mx-pad mx-wait">
      <p>{text}</p>
      {onRetry && <button className="retry" onClick={onRetry}><RotateCw size={16} aria-hidden="true" />Try again</button>}
    </div>
  );
}

// a player's page, from /player?id=92 (&season=2025-26 picks a season; default is his latest)
export default function PlayerPage() {
  const q = new URLSearchParams(location.search);
  const id = q.get("id");
  const [player, retryPlayer] = useApi(`/player?id=${encodeURIComponent(id)}`);
  const p = player.data;
  const seasons = p ? [...new Set(p.seasons.map(r => r.season))] : [];
  const [picked, setPicked] = useState(q.get("season"));
  const season = seasons.includes(picked) ? picked : seasons[0];
  const [detail, retryDetail] = useSeasons(id, seasons, season);
  const s = detail.status === "error" ? null : detail.data;
  const stale = detail.status === "loading" && s != null;

  useEffect(() => { if (p) document.title = `${p.name} · FotGenie`; }, [p]);

  // "Open profile" in the home page's value popup links to #value-breakdown: once the season has loaded (so the
  // side column has its final height), jump there and move focus to it
  const jumped = useRef(false);
  useEffect(() => {
    if (jumped.current || !p || !s || location.hash !== "#value-breakdown") return;
    jumped.current = true;
    requestAnimationFrame(() => {
      const el = document.getElementById("value-breakdown");
      if (!el) return;
      el.scrollIntoView({ block: "start" });
      el.focus({ preventScroll: true });
    });
  }, [p, s]);
  useEffect(() => () => { document.title = "FotGenie · Premier League"; }, []);

  // the season goes in the address so the page can be shared or reloaded as it is
  const pick = next => {
    setPicked(next);
    history.replaceState(history.state, "", `/player?${new URLSearchParams({ id, season: next })}`);
  };

  return (
    <>
      <main className="mx-page pl-page" id="main" aria-busy={player.status === "loading" || detail.status === "loading"}>
        <div className="mx-top">
          <a className="mx-back" href="/" onClick={onBack}><ChevronLeft size={16} strokeWidth={2.2} aria-hidden="true" />Back</a>
        </div>

        {player.status === "loading" && <div className="mx-panel mx-pad mx-wait"><span className="mx-muted">Loading player…</span></div>}
        {player.status === "missing" && <Problem text="There's no player at this address. Search for him from the home page." />}
        {player.status === "error" && <Problem text="Couldn't load this player. Check the API is running." onRetry={retryPlayer} />}

        {p && (
          <div className="mx-body pl-body">
            <section className="mx-panel">
              <Header p={p} />
              <div className="pl-season-row">
                <h2 className="visually-hidden">Season</h2>
                <SeasonPicker seasons={seasons} season={season} onPick={pick} />
                {s && <span className="mx-muted">{s.all_clubs ? s.club.split(" -> ").join(", then ") : s.club}{s.current ? " · in progress" : ""}</span>}
              </div>
            </section>

            {detail.status === "error" && <Problem text={`Couldn't load his ${season} season. Check the API is running.`} onRetry={retryDetail} />}

            <div className={`pl-grid${stale ? " pl-stale" : ""}`}>
              <div className="pl-main">
                {s ? <ErrorBoundary panel label="season performance" resetKey={season}><Percentiles s={s} /></ErrorBoundary> : detail.status !== "error" && <div className="mx-panel pl-card pl-wait" aria-hidden="true"><span className="sk" /><span className="sk" /><span className="sk" /></div>}
              </div>
              <div className="pl-side">
                <section className="mx-panel pl-card">
                  <div className="pl-card-h"><h2>{s?.season ?? season} season</h2></div>
                  {s ? <ErrorBoundary label="season summary" resetKey={season}><Summary s={s} /></ErrorBoundary> : <div className="pl-wait" aria-hidden="true"><span className="sk" /><span className="sk" /></div>}
                </section>
                <section className="mx-panel pl-card">
                  <div className="pl-card-h"><h2>Market value</h2></div>
                  <ErrorBoundary label="market value chart" resetKey={season}><ValueChart values={p.values} season={season} model={p.model_values ?? []} /></ErrorBoundary>
                </section>
                {p.valuation && <ErrorBoundary panel label="value outlook"><ValueCard v={p.valuation} /></ErrorBoundary>}
                {p.valuation?.breakdown && <ErrorBoundary panel label="value breakdown"><ValueBreakdown v={p.valuation} /></ErrorBoundary>}
                <section className="mx-panel pl-card">
                  <div className="pl-card-h"><h2>Career</h2></div>
                  <ErrorBoundary label="career history" resetKey={season}><Career p={p} season={season} onPick={pick} /></ErrorBoundary>
                </section>
              </div>
              {/* under the season's stats, not below the whole grid, so a short stats panel (goalkeepers) leaves no gap */}
              <section className="mx-panel pl-card pl-matches">
                <div className="pl-card-h"><h2>Matches</h2></div>
                {s ? <ErrorBoundary label="match list" resetKey={season}><MatchLog s={s} /></ErrorBoundary> : <div className="pl-wait" aria-hidden="true"><span className="sk" /><span className="sk" /></div>}
              </section>
            </div>

          </div>
        )}
      </main>
      <Footer />
    </>
  );
}
