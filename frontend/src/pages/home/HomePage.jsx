import { useCallback, useEffect, useMemo, useState } from "react";
import { clubs } from "../../data/clubs.js";
import { getJson } from "../../helpers/api.js";
import { shortDay, kickTime, tzLabel } from "../../helpers/time.js";
import Footer from "../../shared-components/Footer.jsx";
import PlaceholderPanel from "../../shared-components/PlaceholderPanel.jsx";
import BackgroundVideo from "./BackgroundVideo.jsx";
import HomeBanner from "./HomeBanner.jsx";
import TablePanel from "./TablePanel.jsx";
import FixturesPanel from "./FixturesPanel.jsx";
import LeaguesPanel from "./LeaguesPanel.jsx";
import TransferValuesPanel from "./TransferValuesPanel.jsx";
import NewsPanel from "./NewsPanel.jsx";

const stagger = i => ({ "--i": i });

// home page: video background, banner with countdown and search, then the three columns of panels
export default function HomePage({ searchRef }) {
  // status is "loading", "error" or "ready"
  const [state, setState] = useState({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  // load fixtures, table and transfer values from the API; runs again on Try again
  useEffect(() => {
    const abort = new AbortController();
    Promise.all([
      getJson("/fixtures", abort.signal),
      getJson("/table", abort.signal),
      getJson("/players/top-values?limit=5", abort.signal),
    ])
      .then(([fixtures, table, values]) => {
        // the API answered but the schedule is empty: say how to fill it
        if (!fixtures.gameweeks[fixtures.next_gameweek]?.length) {
          setState({ status: "error", errorText: "No fixtures in the database yet. Run src/matches/Load_fpl_fixtures.py, then try again." });
          return;
        }
        setState({ status: "ready", fixtures, table, values });
      })
      .catch(() => {
        if (!abort.signal.aborted) setState({ status: "error", errorText: "Couldn't load the latest data. Check the API is running." });
      });
    return () => abort.abort();
  }, [attempt]);

  const retry = useCallback(() => { setState({ status: "loading" }); setAttempt(a => a + 1); }, []);

  const searchItems = useMemo(() => [
    ...Object.keys(clubs).map(t => ({ name: t, kind: "Team", club: t })),
    ...(state.values?.players ?? []).map(p => ({ name: p.player_name, kind: "Player", club: p.club }))
  ], [state.values]);

  const ready = state.status === "ready";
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
        opener={ready ? fixtures.gameweeks[nextGw][0] : null}
        table={table}
        searchItems={searchItems}
        searchRef={searchRef}
      />
      <main className="hub" aria-busy={state.status === "loading"}>
        <div className="col left">
          <LeaguesPanel style={stagger(0)} />
          {ready
            ? <TablePanel table={table} style={stagger(1)} />
            : <PlaceholderPanel title="Table" rows={6} status={state.status} style={stagger(1)} />}
        </div>
        <div className="col mid">
          {ready
            ? <FixturesPanel gameweeks={fixtures.gameweeks} nextGw={nextGw} style={stagger(2)} />
            : <PlaceholderPanel title="Upcoming fixtures" rows={8} status={state.status} style={stagger(2)} />}
        </div>
        <div className="col right">
          {ready
            ? <TransferValuesPanel values={values} style={stagger(3)} />
            : <PlaceholderPanel title="Transfer value" rows={5} status={state.status} style={stagger(3)} />}
          <NewsPanel style={stagger(4)} />
        </div>
      </main>
      <Footer>
        {ready && fixtures.loaded_at && `Fixtures updated ${shortDay(fixtures.loaded_at)}, ${kickTime(fixtures.loaded_at)} ${tzLabel}.`}
      </Footer>
    </>
  );
}
