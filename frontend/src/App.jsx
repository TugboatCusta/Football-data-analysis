import { Activity, lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { EASE_OUT, skipMotion, trackMotionInput } from "./helpers/motion.js";
import { navigate, onLink } from "./helpers/nav.js";
import TopBar from "./shared-components/TopBar.jsx";
import HomePage from "./pages/home/HomePage.jsx";
import ErrorBoundary from "./shared-components/ErrorBoundary.jsx";

// Keep the home search immediately available for Ctrl+K from every page.
const MatchPage = lazy(() => import("./pages/match/MatchPage.jsx"));
const MatchesPage = lazy(() => import("./pages/matches/MatchesPage.jsx"));
const PlayerPage = lazy(() => import("./pages/player/PlayerPage.jsx"));
const PlayersPage = lazy(() => import("./pages/players/PlayersPage.jsx"));
const LeaguePage = lazy(() => import("./pages/league/LeaguePage.jsx"));
const TeamPage = lazy(() => import("./pages/team/TeamPage.jsx"));
const TrackRecordPage = lazy(() => import("./pages/track/TrackRecordPage.jsx"));

// the header's sections in their order on screen (home is the logo, at the left)
const TABS = ["/", "/matches", "/teams", "/players", "/track-record"];

function NotFound() {
  useEffect(() => {
    document.title = "Page not found · FotGenie";
    return () => { document.title = "FotGenie · Premier League"; };
  }, []);
  return <main id="main" className="crash-page">
    <h1>404 · Page not found</h1>
    <p>Check the address or browse the latest Premier League fixtures.</p>
    <div>
      <a className="retry" href="/" onClick={onLink}>Home</a>
      <a className="crash-home" href="/matches" onClick={onLink}>Matches</a>
    </div>
  </main>;
}

// site shell: the top bar and the current page, picked from the address
export default function App() {
  const searchRef = useRef(null);
  const searchRequested = useRef(false);
  const [address, setAddress] = useState(location.pathname + location.search);
  const path = address.split("?")[0] === "/index.html" ? "/" : address.split("?")[0];
  const viewingClubFromHome = path === "/team" && !!history.state?.homeReturn;
  const previousPath = useRef(path);
  useLayoutEffect(trackMotionInput, []);

  useLayoutEffect(() => {
    const from = previousPath.current;
    previousPath.current = path;
    const linked = (parent, child) =>
      (parent === "/" && child === "/league") ||
      (parent === "/matches" && (child === "/match" || child === "/team")) ||
      (parent === "/match" && child === "/team");
    const opening = linked(from, path);
    const returning = linked(path, from);
    // header tabs slide in from the side they sit on, so moving right brings the page in from the right
    const tab = TABS.indexOf(path), was = TABS.indexOf(from);
    const sideways = from !== path && tab >= 0 && was >= 0;
    if (!(opening || returning || sideways) || skipMotion()) return;

    const forward = sideways ? tab > was : opening;
    const transition = document.getElementById("main")?.animate?.(
      [{ opacity: 0.5, translate: forward ? "8px" : "-8px" },
       { opacity: 1, translate: "0px" }],
      { duration: 190, easing: EASE_OUT },
    );
    return () => transition?.cancel();
  }, [path]);

  // in-app links and the browser's back/forward both change the page
  useEffect(() => {
    const onNav = () => setAddress(location.pathname + location.search);
    addEventListener("navigate", onNav);
    addEventListener("popstate", onNav);
    return () => { removeEventListener("navigate", onNav); removeEventListener("popstate", onNav); };
  }, []);

  useLayoutEffect(() => {
    if (path === "/" && searchRequested.current) {
      searchRequested.current = false;
      searchRef.current?.focus({ preventScroll: true });
    }
  }, [path]);

  const focusSearch = useCallback(() => {
    if (path !== "/") {
      searchRequested.current = true;
      navigate("/");
      return;
    }
    searchRef.current?.focus({ preventScroll: true });
    scrollTo({ top: 0 }); // instant: keyboard shortcuts shouldn't animate
  }, [path]);

  // Ctrl K (Cmd K on Mac) jumps to search
  useEffect(() => {
    const onKey = e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); focusSearch(); }
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [focusSearch]);

  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <TopBar onSearch={focusSearch} home={path === "/"} />
      {/* Preserve the open table, forecasts and gameweek while visiting a club. */}
      <ErrorBoundary page resetKey={address}>
      {(path === "/" || viewingClubFromHome) &&
        <Activity mode={viewingClubFromHome ? "hidden" : "visible"}>
          <HomePage searchRef={searchRef} hidden={viewingClubFromHome} />
        </Activity>}
      <Suspense fallback={<main id="main" className="mx-page" aria-busy="true"><span className="mx-muted" role="status">Loading…</span></main>}>
      {path === "/" ? null
        : path === "/matches" ? <MatchesPage />
        : path === "/players" ? <PlayersPage />
        : path === "/track-record" ? <TrackRecordPage />
        : address.startsWith("/match?") ? <MatchPage key={address} />
        : address.startsWith("/player?") ? <PlayerPage key={address.split("&")[0]} />
        : path === "/team" || path === "/teams" ? <TeamPage key={address} />
        : path === "/league" ? <LeaguePage />
        : <NotFound />}
      </Suspense>
      </ErrorBoundary>
    </>
  );
}
