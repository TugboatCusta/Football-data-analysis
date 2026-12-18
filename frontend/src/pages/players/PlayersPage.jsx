import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { euros, getJson } from "../../helpers/api.js";
import { dayMonthYear } from "../../helpers/time.js";
import { EASE_OUT, skipMotion } from "../../helpers/motion.js";
import { onLink, playerUrl, teamUrl } from "../../helpers/nav.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import PlayerPhoto from "../../shared-components/PlayerPhoto.jsx";
import Footer from "../../shared-components/Footer.jsx";
import "./players.css";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";

// fallback when a player has no photo: first letters of his first two names
const initials = name => name.split(" ").filter(Boolean).map(w => w[0]).slice(0, 2).join("");

const PAGE = 25;
const POSITIONS = { GKP: "Goalkeepers", DEF: "Defenders", MID: "Midfielders", FWD: "Forwards" };
// short codes keep the position column narrow; the full name is in the tooltip
const POSITION = { GKP: ["GK", "Goalkeeper"], DEF: ["DEF", "Defender"], MID: ["MID", "Midfielder"], FWD: ["FWD", "Forward"] };
// columns: heading, longer description for the tooltip and sort menu, decimals;
// rate stats only rank with enough minutes, low means fewer is better
const COLS = {
  age: { head: "Age", title: "Age" },
  apps: { head: "Appearances", title: "Appearances" },
  minutes: { head: "Minutes", title: "Minutes" },
  goals: { head: "Goals", title: "Goals" },
  assists: { head: "Assists", title: "Assists" },
  xg: { head: "Expected goals", title: "Expected goals", dp: 1 },
  xa: { head: "Expected assists", title: "Expected assists", dp: 1 },
  rating: { head: "Rating", title: "Average match rating", dp: 2 },
  value_eur: { head: "Market value", title: "Latest recorded Transfermarkt value", eur: true },
  shots: { head: "Shots", title: "Shots" },
  goals_per90: { head: "Goals per 90 minutes", title: "Goals per 90 minutes", dp: 2, rate: true },
  dribbles: { head: "Dribbles won", title: "Successful dribbles" },
  shots_on_target: { head: "Shots on target", title: "Shots on target" },
  chances_created: { head: "Chances created", title: "Chances created" },
  clearances: { head: "Clearances", title: "Clearances" },
  blocked_shots: { head: "Blocked shots", title: "Blocked shots" },
  aerials_won: { head: "Aerial duels won", title: "Aerial duels won" },
  key_passes: { head: "Key passes", title: "Key passes" },
  big_chances_created: { head: "Big chances created", title: "Big chances created" },
  pass_pct: { head: "Pass accuracy (%)", title: "Pass accuracy, as a percentage of passes", dp: 1, rate: true },
  tackles_won: { head: "Tackles won", title: "Tackles won" },
  interceptions: { head: "Interceptions", title: "Interceptions" },
  recoveries: { head: "Ball recoveries", title: "Ball recoveries" },
  duels_won: { head: "Duels won", title: "Duels won" },
  saves: { head: "Saves", title: "Saves" },
  conceded: { head: "Goals conceded", title: "Goals conceded", low: true },
  save_pct: { head: "Save rate (%)", title: "Save rate, as a percentage of shots on target faced", dp: 1, rate: true },
  clean_sheets: { head: "FPL clean sheets", title: "FPL clean sheets" },
};
// stat views: label, columns, default sort
const VIEWS = {
  general: { label: "General", cols: ["age", "apps", "minutes", "goals", "assists", "xg", "xa", "rating", "value_eur"], sort: "rating" },
  attack: { label: "Attack", cols: ["minutes", "goals", "shots", "shots_on_target", "xg", "goals_per90", "dribbles"], sort: "goals" },
  creativity: { label: "Creativity", cols: ["minutes", "assists", "xa", "key_passes", "big_chances_created", "pass_pct"], sort: "assists" },
  defence: { label: "Defence", cols: ["minutes", "tackles_won", "interceptions", "clearances", "blocked_shots", "recoveries", "duels_won", "aerials_won"], sort: "tackles_won" },
  gk: { label: "Goalkeeping", cols: ["apps", "minutes", "saves", "conceded", "save_pct", "clean_sheets"], sort: "saves" },
};
const DEFAULTS = { q: "", club: "", pos: "", nat: "", view: "general", sort: "", dir: "", all: "", page: "1" };
// names read A to Z and "fewer is better" stats lowest first; everything else starts highest first
const naturalAsc = key => key === "name" || !!COLS[key]?.low;

const fold = s => (s ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
// a rate from too few minutes is shown faintly and never ranked
const sortValue = (p, key) => COLS[key]?.rate && !p.ranked ? null : p[key];
const formats = {};
const number = (v, dp = 0) => (formats[dp] ??= new Intl.NumberFormat("en-GB", { minimumFractionDigits: dp, maximumFractionDigits: dp })).format(v);
const cell = (p, key) => {
  const v = p[key], c = COLS[key];
  if (v == null) return "—";
  return c.eur ? euros(v) : number(v, c.dp);
};

// filters live in the address so a copied link opens the same view; history.state is kept
function useFilters() {
  const [filters, set] = useState(() => ({ ...DEFAULTS, ...Object.fromEntries(new URLSearchParams(location.search)) }));
  function change(patch) {
    const next = { ...filters, page: "1", ...patch };
    const params = new URLSearchParams(Object.entries(next).filter(([k, v]) => v && v !== DEFAULTS[k]));
    history.replaceState(history.state, "", "/players" + (params.size ? "?" + params : ""));
    set(next);
  }
  return [filters, change];
}

function sortRows(rows, key, asc) {
  const dir = asc ? -1 : 1;
  if (key === "name") return [...rows].sort((a, b) => -dir * a.name.localeCompare(b.name));
  // players with no figure stay at the bottom whichever way the column is sorted
  return [...rows].sort((a, b) => {
    const x = sortValue(a, key), y = sortValue(b, key);
    return (x == null) - (y == null) || dir * ((y ?? 0) - (x ?? 0)) || a.name.localeCompare(b.name);
  });
}

// After a filter, sort or page change, rows still on screen glide from their old place to the new one,
// new rows fade in, and a new stat view crossfades the table. Typing in search and keyboard
// presses update instantly (the quiet flag), since they repeat too often to wait for.
function useRowMotion(body, rows, cols, quietRef) {
  const last = useRef(new Map());
  const lastCols = useRef(cols);
  useLayoutEffect(() => {
    const tbody = body.current;
    if (!tbody) return;
    const before = last.current, colsChanged = lastCols.current !== cols;
    const now = new Map([...tbody.rows].map(tr => [tr.dataset.id, tr.offsetTop]));
    last.current = now;
    lastCols.current = cols;
    const still = quietRef.current;
    quietRef.current = false;
    if (!before.size || skipMotion()) return;
    let entering = 0;
    for (const tr of tbody.rows) {
      // a row caught mid-slide starts its next move from where it is on screen, not where it was headed
      const moving = tr.getAnimations();
      const drift = moving.length ? new DOMMatrixReadOnly(getComputedStyle(tr).transform).m42 : 0;
      moving.forEach(a => a.cancel());
      if (still) continue;
      const from = before.get(tr.dataset.id), shift = from + drift - now.get(tr.dataset.id);
      // a jump across most of the table reads better as a fresh row than a long slide
      if (from == null || Math.abs(shift) > 520) {
        tr.animate([{ opacity: 0, transform: "translateY(6px)" }, { opacity: 1, transform: "none" }],
          { duration: 160, delay: Math.min(entering++, 6) * 10, easing: EASE_OUT, fill: "backwards" });
      } else if (Math.abs(shift) > 0.5) {
        tr.animate([{ transform: `translateY(${shift}px)` }, { transform: "none" }], { duration: 220, easing: EASE_OUT });
      }
    }
    if (colsChanged && !still) {
      tbody.closest("table").animate([{ opacity: 0.35 }, { opacity: 1 }], { duration: 180, easing: EASE_OUT });
    }
  }, [body, rows, cols, quietRef]);
}

function StatTable({ rows, cols, sort, asc, onSort, start, quietRef }) {
  const body = useRef(null);
  useRowMotion(body, rows, cols, quietRef);
  const ariaSort = key => sort === key ? (asc ? "ascending" : "descending") : undefined;
  // the arrow shows the current direction; clicking the sorted heading again reverses it
  const label = (key, text, title) => {
    const on = sort === key, up = on ? asc : naturalAsc(key);
    return <button className={[on && "on", up && "up"].filter(Boolean).join(" ") || undefined} onClick={e => onSort(key, e)}
      title={on ? `${title}: ${asc ? "lowest" : "highest"} first. Click to reverse` : `Sort by ${title.toLowerCase()}`}>
      <ArrowDown size={14} strokeWidth={2.4} aria-hidden="true" /><span>{text}</span>
    </button>;
  };
  return (
    <table>
      <thead>
        <tr>
          <th scope="col" className="lead" aria-sort={ariaSort("name")}>
            {label("name", "Player", "Name")}
          </th>
          <th scope="col" className="pd-text">Position</th>
          {cols.map(k => (
            <th scope="col" key={k} aria-sort={ariaSort(k)}>
              {label(k, COLS[k].head, COLS[k].title)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody ref={body}>
        {rows.map((p, i) => (
          <tr key={p.id} data-id={p.id} className={p.minutes ? "" : "idle"}>
            <th scope="row" className="lead">
              <div className="who">
                <span className="rk">{start + i + 1}</span>
                <span className="pd-face">
                  <span className="pd-face-frame">
                    <PlayerPhoto photos={p.photos} size={36} fallback={<span className="pd-initials" aria-hidden="true">{initials(p.short_name)}</span>} />
                  </span>
                </span>
                <span>
                  <a href={playerUrl(p.id)} onClick={onLink}>{p.name}</a>
                  <small><ClubBadge team={p.club} /><span className="pd-club-text"><a href={teamUrl(p.club)} onClick={onLink}>{p.club}</a>{p.moved_from && <> · from {p.moved_from}</>}{p.nationality && <> · {p.nationality}</>}</span></small>
                </span>
              </div>
            </th>
            <td className="pd-text">{POSITION[p.position]
              ? <span className="pos" title={POSITION[p.position][1]}>{POSITION[p.position][0]}</span> : "—"}</td>
            {cols.map(k => {
              const thin = COLS[k].rate && !p.ranked && p[k] != null;
              return <td key={k} className={[sort === k && "on", thin && "thin"].filter(Boolean).join(" ") || undefined}
                title={k === "value_eur" && p.value_date ? dayMonthYear(p.value_date) : thin ? "Too few minutes to rank" : undefined}>{cell(p, k)}</td>;
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Results({ rows, view, onView, sort, asc, onSort, start, quietRef }) {
  return (
    <section className="pd-results" aria-label="Players">
      <div className="pd-tabs" role="group" aria-label="Stat view">
        {Object.entries(VIEWS).map(([k, v]) =>
          <button key={k} aria-pressed={view === k} onClick={e => onView(k, e)}>{v.label}</button>)}
      </div>
      <div className="pd-scroll">
        <StatTable rows={rows} cols={VIEWS[view].cols} sort={sort} asc={asc} onSort={onSort} start={start} quietRef={quietRef} />
      </div>
    </section>
  );
}

function Directory({ data }) {
  const [f, change] = useFilters();
  const quietRef = useRef(false);
  const resultsRef = useRef(null);
  // a click with detail 0 came from Enter or Space, not the mouse
  const byKeyboard = e => { if (e?.detail === 0) quietRef.current = true; };
  const view = VIEWS[f.view] ? f.view : "general";
  const sort = f.sort === "name" || VIEWS[view].cols.includes(f.sort) ? f.sort : VIEWS[view].sort;
  // goalkeepers get their own stats; leaving the filter goes back to the general view
  const changePos = pos => change({ pos, ...(pos === "GKP" ? { view: "gk", sort: "", dir: "" } : view === "gk" ? { view: "general", sort: "", dir: "" } : {}) });
  const changeView = (v, e) => { byKeyboard(e); change({ view: v, sort: "", dir: "" }); };
  const asc = naturalAsc(sort) !== (f.dir === "flip");
  // a new column starts in its natural order; the sorted column flips
  const changeSort = (key, e) => {
    byKeyboard(e);
    change({ sort: key, dir: key === sort && !f.dir ? "flip" : "" });
  };
  const clubs = useMemo(() => [...new Set(data.players.map(p => p.club))].sort(), [data]);
  const nations = useMemo(() => [...new Set(data.players.map(p => p.nationality).filter(Boolean))].sort(), [data]);

  const filtered = useMemo(() => {
    const q = fold(f.q.trim());
    return sortRows(data.players.filter(p =>
      (f.all || p.minutes > 0) && (!f.club || p.club === f.club) && (!f.pos || p.position === f.pos) &&
      (!f.nat || p.nationality === f.nat) && (!q || fold(p.name).includes(q) || fold(p.short_name).includes(q))
    ), sort, asc);
  }, [data, f, sort, asc]);

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE));
  const page = Math.min(pages, Math.max(1, parseInt(f.page) || 1));
  const start = (page - 1) * PAGE;
  const shown = useMemo(() => filtered.slice(start, start + PAGE), [filtered, start]);
  // a new page starts at its first row; jump back up if the table top has scrolled away
  const turn = n => {
    change({ page: String(n) });
    const top = resultsRef.current?.getBoundingClientRect().top;
    if (top < 80) scrollBy({ top: top - 96 });
  };
  const sortLabel = sort === "name" ? (asc ? "name, A to Z" : "name, Z to A")
    : COLS[sort].title.toLowerCase() + (asc ? ", lowest first" : ", highest first");
  const countText = `${filtered.length} ${filtered.length === 1 ? "player" : "players"} · sorted by ${sortLabel}`;
  // screen readers hear the count once typing or filtering settles, not on every keystroke
  const [announced, setAnnounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setAnnounced(countText), 700);
    return () => clearTimeout(t);
  }, [countText]);

  return <>
    <div className="pd-tools" role="search">
      <label className="pd-search">
        <Search size={16} aria-hidden="true" />
        <span className="pd-sr">Search players</span>
        <input type="search" name="q" autoComplete="off" spellCheck="false" placeholder="Search players…"
          value={f.q} onChange={e => { quietRef.current = true; change({ q: e.target.value }); }} />
      </label>
      <label><span className="pd-sr">Club</span>
        <select name="club" autoComplete="off" value={f.club} onChange={e => change({ club: e.target.value })}>
          <option value="">All clubs</option>
          {clubs.map(c => <option key={c}>{c}</option>)}
        </select>
      </label>
      <label><span className="pd-sr">Position</span>
        <select name="pos" autoComplete="off" value={f.pos} onChange={e => changePos(e.target.value)}>
          <option value="">All positions</option>
          {Object.entries(POSITIONS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      <label><span className="pd-sr">Nationality</span>
        <select name="nat" autoComplete="off" value={f.nat} onChange={e => change({ nat: e.target.value })}>
          <option value="">All nationalities</option>
          {nations.map(n => <option key={n}>{n}</option>)}
        </select>
      </label>
      <label className="pd-check">
        <input type="checkbox" name="all" checked={!!f.all} onChange={e => change({ all: e.target.checked ? "1" : "" })} />
        Include unused players
      </label>
    </div>

    <p className="pd-count" aria-hidden="true">{countText}</p>
    <p className="pd-sr" role="status">{announced}</p>

    {shown.length
      ? <div ref={resultsRef}><ErrorBoundary panel label="players table" resetKey={view}><Results rows={shown} view={view} onView={changeView} sort={sort} asc={asc} start={start} onSort={changeSort} quietRef={quietRef} /></ErrorBoundary></div>
      : <p className="pd-empty">No players match these filters.</p>}

    {pages > 1 && <nav className="pd-pages" aria-label="Pages">
      <button aria-label="Previous page" disabled={page === 1} onClick={() => turn(page - 1)}><ChevronLeft size={18} aria-hidden /></button>
      <span>Page {page} of {pages}</span>
      <button aria-label="Next page" disabled={page === pages} onClick={() => turn(page + 1)}><ChevronRight size={18} aria-hidden /></button>
    </nav>}
  </>;
}

// kept for the visit, so returning from a profile draws the table at once and can restore the scroll
let cached = null;

export default function PlayersPage() {
  const [data, setData] = useState(cached);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    document.title = "Players · FotGenie";
    const controller = new AbortController();
    getJson("/players/directory", controller.signal).then(d => { cached = d; setData(d); }).catch(() => {
      if (!controller.signal.aborted && !cached) setData(false);
    });
    return () => { controller.abort(); document.title = "FotGenie · Premier League"; };
  }, [attempt]);

  // Back from a player or club returns to the same row
  const ready = !!data;
  useLayoutEffect(() => {
    const y = history.state?.playersScroll;
    if (ready && y != null) scrollTo({ top: y });
  }, [ready]);
  const remember = e => {
    if (e.target.closest("a[href]")) history.replaceState({ ...history.state, playersScroll: scrollY }, "");
  };

  return <>
    <main id="main" className="players-dir" aria-busy={data === null} onClickCapture={remember}>
      <div className="pd-bar">
        <h1>Players</h1>
        <p>Premier League{data && " · " + data.season.replace("-", "/")}</p>
      </div>
      {data === null && <p className="pd-empty" role="status">Loading players…</p>}
      {data === false && <p className="pd-empty" role="alert">
        Couldn’t load players. <button className="retry" onClick={() => { setData(null); setAttempt(a => a + 1); }}>Try again</button>
      </p>}
      {data && <Directory data={data} />}
    </main>
    <Footer>Season totals cover all clubs. Stats come from Sportmonks, with expected goals, expected assists and clean sheets from Fantasy Premier League. Each market value uses the latest Transfermarkt price on file for that player. Dates vary by player.</Footer>
  </>;
}
