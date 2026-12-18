import { useEffect, useState } from "react";
import { ChevronLeft, RotateCw } from "lucide-react";
import { getJson } from "../../helpers/api.js";
import { onBack, onLink } from "../../helpers/nav.js";
import Footer from "../../shared-components/Footer.jsx";
import MatchView from "./MatchView.jsx";

// one fixture's page, from /match?home=...&away=...
export default function MatchPage() {
  const q = new URLSearchParams(location.search);
  const home = q.get("home"), away = q.get("away"), date = q.get("date");
  // status is "loading", "error", "missing" or "ready"
  const [state, setState] = useState({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    getJson(`/match?${new URLSearchParams(date ? { home, away, date } : { home, away })}`, abort.signal)
      .then(m => {
        setState({ status: "ready", m });
        document.title = `${m.home.name} v ${m.away.name} · FotGenie`;
      })
      .catch(err => {
        if (abort.signal.aborted) return;
        setState({ status: err.message.endsWith("404") ? "missing" : "error" });
      });
    return () => abort.abort();
  }, [home, away, date, attempt]);

  // leaving the page puts the site title back
  useEffect(() => () => { document.title = "FotGenie · Premier League"; }, []);

  const { m } = state;
  // back to the match's gameweek; an earlier season's match goes back to the current fixtures
  const fromMatches = history.state?.fromMatches;
  const backHref = fromMatches ? "/matches" : m?.gameweek ? `/?gw=${m.gameweek}` : "/";
  const goBack = fromMatches ? onBack : onLink;

  return (
    <>
      <main className="mx-page" id="main" aria-busy={state.status === "loading"}>
        <div className="mx-top">
          <a className="mx-back" href={backHref} onClick={goBack}><ChevronLeft size={16} strokeWidth={2.2} aria-hidden="true" />{fromMatches ? "Matches" : "Fixtures"}</a>
        </div>
        <h1 className="visually-hidden">{home} v {away}</h1>

        {state.status === "loading" && <div className="mx-panel mx-pad mx-wait"><span className="mx-muted">Loading {home} v {away}…</span></div>}
        {state.status === "missing" && (
          <div className="mx-panel mx-pad mx-wait">
            <p>There's no {home} v {away} fixture this season.</p>
            <a className="mx-back" href={backHref} onClick={goBack}>Back to {fromMatches ? "Matches" : "the fixtures"}</a>
          </div>
        )}
        {state.status === "error" && (
          <div className="mx-panel mx-pad mx-wait">
            <p>Couldn't load this match. Please try again in a moment.</p>
            <button className="retry" onClick={() => { setState({ status: "loading" }); setAttempt(a => a + 1); }}><RotateCw size={16} aria-hidden="true" />Try again</button>
          </div>
        )}
        {state.status === "ready" && (
          <div className="mx-body"><MatchView m={m} /></div>
        )}
      </main>
      <Footer />
    </>
  );
}
