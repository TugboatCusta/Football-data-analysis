// moving between pages without a full reload; App listens for "navigate" and re-reads the address
export const navigate = url => {
  history.pushState(null, "", url);
  dispatchEvent(new Event("navigate"));
  scrollTo({ top: 0 });
};

// onClick for in-app links: plain clicks stay in the app, Ctrl/Cmd/middle clicks open a new tab as usual
export const onLink = e => {
  if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  navigate(e.currentTarget.getAttribute("href"));
};

// address of a fixture's match page; a date picks a match already played, including earlier seasons
export const matchUrl = (home, away, date) => `/match?${new URLSearchParams(date ? { home, away, date } : { home, away })}`;
