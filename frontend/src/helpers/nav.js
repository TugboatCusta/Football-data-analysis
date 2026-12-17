// moving between pages without a full reload; App listens for "navigate" and re-reads the address
// in-app entries are marked, so a Back button knows the previous page is ours
export const navigate = url => {
  const entry = { inApp: true };
  if (location.pathname === "/matches" && url.startsWith("/match?")) entry.fromMatches = true;
  if (["/matches", "/match"].includes(location.pathname) && url.startsWith("/team?")) {
    entry.matchReturn = location.pathname + location.search + location.hash;
  }
  if (location.pathname === "/" && url.startsWith("/team?")) {
    entry.homeReturn = location.pathname + location.search + location.hash;
    history.replaceState({ ...history.state, homeScroll: scrollY }, "");
  }
  history.pushState(entry, "", url);
  dispatchEvent(new Event("navigate"));
  scrollTo({ top: 0 });
};

const plainClick = e => !e.defaultPrevented && e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey;

// onClick for in-app links: plain clicks stay in the app, Ctrl/Cmd/middle clicks open a new tab as usual
export const onLink = e => {
  if (!plainClick(e)) return;
  e.preventDefault();
  navigate(e.currentTarget.getAttribute("href"));
};

// A direct visit has no in-app history. Follow the link's fallback instead.
export const onBack = e => {
  if (!plainClick(e)) return;
  if (!history.state?.inApp) return onLink(e);
  e.preventDefault();
  history.back();
};

// address of a player's page
export const playerUrl = id => `/player?id=${id}`;
export const teamUrl = name => `/team?${new URLSearchParams({name})}`;

// address of a fixture's match page; a date picks a match already played, including earlier seasons
export const matchUrl = (home, away, date) => `/match?${new URLSearchParams(date ? { home, away, date } : { home, away })}`;
