import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from "react";
import { clubs } from "../../data/clubs.js";
import { getJson } from "../../helpers/api.js";
import { loadStyles } from "../../helpers/styles.js";
import { playerUrl, teamUrl } from "../../helpers/nav.js";
import { shortDay, kickTime, tzLabel } from "../../helpers/time.js";
import Footer from "../../shared-components/Footer.jsx";
import PlaceholderPanel from "../../shared-components/PlaceholderPanel.jsx";
import BackgroundVideo from "./BackgroundVideo.jsx";
import HomeBanner from "./HomeBanner.jsx";
import TablePanel from "./TablePanel.jsx";
import FixturesPanel from "./FixturesPanel.jsx";
import LeaguesPanel from "./LeaguesPanel.jsx";
import TransferValuesPanel from "./TransferValuesPanel.jsx";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";
import SearchBox from "../../shared-components/SearchBox.jsx";


// home page: video background, banner with countdown and search, then the three columns of panels
export default function HomePage({ searchRef, hidden = false }) {
  // status is "loading", "error" or "ready"
  const [state, setState] = useState({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  // load fixtures, table and transfer values (with forecasts) from the API; runs again on Try again
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([
      getJson("/fixtures", abort.signal),
      getJson("/table", abort.signal),
      getJson("/values?top=50&limit=50", abort.signal).catch(() => null),
      loadStyles(), // before the rows draw, so the tags don't push them down; never fails
    ])
      .then(([fixtures, table, values]) => {
        if (abort.signal.aborted) return;
        // A blank gameweek is valid as long as the season has other fixtures.
        if (!Object.values(fixtures.gameweeks).some(week => week.length)) {
          setState({ status: "error", errorText: "The fixture schedule is unavailable. Try again later." });
          return;
        }
        setState({ status: "ready", fixtures, table, values });
      })
      .catch(() => {
        if (!abort.signal.aborted) setState({ status: "error", errorText: "Couldn't load the latest data. Please try again in a moment." });
      });
    return () => abort.abort();
  }, [attempt]);

  // The club list is local. Fetch the player index only when search is used.
  const [players, setPlayers] = useState([]);
  const [playerStatus, setPlayerStatus] = useState("idle");
  useEffect(() => {
    if (playerStatus !== "loading") return;
    const abort = new AbortController();
    getJson("/players", abort.signal).then(data => {
      if (abort.signal.aborted) return;
      setPlayers(data);
      setPlayerStatus("ready");
    }).catch(() => {
      if (!abort.signal.aborted) setPlayerStatus("error");
    });
    return () => abort.abort();
  }, [playerStatus]);

  const retry = useCallback(() => { setState({ status: "loading" }); setAttempt(a => a + 1); }, []);

  const searchItems = useMemo(() => [
    ...Object.keys(clubs).map(t => ({ name: t, kind: "Team", club: t, url:teamUrl(t) })),
    // players at a club this season first
    ...[...players].sort((a, b) => b.season.localeCompare(a.season))
      .map(p => ({ name: p.name, short_name: p.short_name, kind: "Player", club: p.club, url: playerUrl(p.id) })),
  ], [players]);

  const ready = state.status === "ready";
  useLayoutEffect(() => {
    if (!ready || history.state?.homeScroll == null) return;
    const { homeScroll, ...rest } = history.state;
    scrollTo({ top: homeScroll, behavior: "instant" });
    history.replaceState(rest, "");
  }, [ready]);
  const { fixtures, table, values } = state;
  const nextGw = fixtures?.next_gameweek;

  return (
    <>
      <BackgroundVideo />
      <HomeBanner
        status={state.status}
        errorText={state.errorText}
        onRetry={retry}
        nextGw={nextGw}
        gameweeks={fixtures?.gameweeks}
        dated={ready && Object.values(fixtures.gameweeks).some(week => week.some(m => !m.finished && m.kickoff))}
        complete={ready && Object.values(fixtures.gameweeks).every(week => week.every(m => m.finished))}
        table={table}
        // The banner changes its sibling count as fixtures load. Keep the input mounted.
        search={<SearchBox key="search" items={searchItems} inputRef={searchRef}
          playerStatus={playerStatus} loadPlayers={() => setPlayerStatus("loading")} />}
      />
      <main className="hub" id={hidden ? undefined : "main"} aria-busy={state.status === "loading"}>
        <div className="col left">
          <LeaguesPanel />
          {ready
            ? <ErrorBoundary panel label="table"><TablePanel table={table} /></ErrorBoundary>
            : <PlaceholderPanel title="Table" rows={6} status={state.status} />}
        </div>
        <div className="col mid">
          {ready
            ? <ErrorBoundary panel label="fixtures"><FixturesPanel gameweeks={fixtures.gameweeks} nextGw={nextGw} /></ErrorBoundary>
            : <PlaceholderPanel title="Upcoming fixtures" rows={8} status={state.status} />}
        </div>
        <div className="col right">
          {ready && (values?.undervalued?.length || values?.overvalued?.length || values?.top?.length)
            ? <ErrorBoundary panel label="transfer values"><TransferValuesPanel values={values} /></ErrorBoundary>
            : <PlaceholderPanel title="Transfer value" rows={5} status={ready ? "error" : state.status} />}
        </div>
      </main>
      <Footer>
        {ready && fixtures.loaded_at && `Fixtures updated ${shortDay(fixtures.loaded_at)}, ${kickTime(fixtures.loaded_at)} ${tzLabel}.`}
      </Footer>
    </>
  );
}
