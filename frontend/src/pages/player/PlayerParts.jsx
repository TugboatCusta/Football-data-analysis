import { useLayoutEffect, useRef, useState } from "react";
import { useSlideTo } from "../../helpers/useSlideTo.js";
import { EASE_IN_OUT, EASE_OUT, reducedMotion } from "../../helpers/motion.js";
import { ArrowDown } from "lucide-react";
import { allClubs } from "../../data/clubs.js";
import { euros } from "../../helpers/api.js";
import { matchUrl, onLink } from "../../helpers/nav.js";
import { dayMonth, dayMonthYear, monthYear } from "../../helpers/time.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import PlayerPhoto from "../../shared-components/PlayerPhoto.jsx";

// building blocks for the player page; p is the /player response, s the /player/season response

const GROUPS = {
  GK: ["goalkeeper", "goalkeepers"], CB: ["centre-back", "centre-backs"], FB: ["full-back", "full-backs"],
  CM: ["central midfielder", "central midfielders"], AM: ["winger or attacking midfielder", "wingers and attacking midfielders"],
  ST: ["striker", "strikers"],
};
const initials = name => name.split(" ").filter(Boolean).map(w => w[0]).slice(0, 2).join("");
const dash = <span className="pl-none" title="Not recorded">—</span>;

// the player's photo, or his shirt number (or initials) on the club's colours when there's none
function Photo({ p }) {
  const [, bg, fg] = allClubs[p.club] ?? [null, "#262a30", "#f2f3f5"];
  const none = (
    <span className="pl-frame" style={{ background: bg, color: fg }}>
      <span className="pl-shirt" aria-hidden="true">{p.shirt ?? initials(p.short_name)}</span>
    </span>
  );
  return (
    <div className="pl-photo">
      {/* keyed so a different player starts again from his first photo */}
      <PlayerPhoto key={p.id} photos={p.photos} size={112} fallback={none} priority />
    </div>
  );
}

const FOOT = { left: "Left", right: "Right", both: "Both" };

// name, club and position beside the photo, then a row of facts
// Sportmonks reasons are slugs ("hamstring-injury"); a few read better rewritten
const REASONS = { ill: "Illness", "covid-19": "COVID-19", knock: "Knock", "indirect-card-suspension": "Suspended (yellow cards)",
  "red-card-suspension": "Suspended (red card)", "yellow-card-suspension": "Suspended (yellow cards)", "unknown-injury": "Injury (not disclosed)" };
const reasonText = r => REASONS[r] ?? (r ? r[0].toUpperCase() + r.slice(1).replaceAll("-", " ") : "Not given");

// read once when the page loads; good enough to tell whether a spell is still running
const TODAY = new Date().toISOString().slice(0, 10);

// the spell he's in right now, if any, shown under his name in the header
function Availability({ p }) {
  const out = (p.injuries ?? []).find(i => i.start <= TODAY && (!i.end || i.end >= TODAY));
  if (!out) return null;
  const sus = out.category === "suspended";
  return (
    <p className={`pl-status${sus ? " sus" : ""}`}>
      <span className="pl-status-tag">{sus ? "Suspended" : "Out"}</span>
      <span>
        {reasonText(out.reason)}
        <span className="pl-status-when"> · {out.end ? `expected back ${dayMonthYear(out.end)}` : `since ${dayMonthYear(out.start)}, no return date yet`}</span>
      </span>
    </p>
  );
}

// Transfermarkt country name -> flag code; most names match the browser's own region names,
// the rest (home nations, older or shortened names) are listed here
const FLAG_NAMES = { "Bosnia-Herzegovina": "ba", "Cape Verde": "cv", "Cote d'Ivoire": "ci", Curacao: "cw", "Czech Republic": "cz",
  "DR Congo": "cd", England: "gb-eng", Scotland: "gb-sct", Wales: "gb-wls", "Northern Ireland": "gb-nir", "Korea, South": "kr",
  "St. Kitts & Nevis": "kn", "The Gambia": "gm", "Türkiye": "tr", "United States": "us", "Antigua and Barbuda": "ag",
  "Trinidad and Tobago": "tt", Kosovo: "xk" };
const REGIONS = (() => {
  const names = new Intl.DisplayNames(["en"], { type: "region" }), out = {};
  for (let a = 65; a < 91; a++) for (let b = 65; b < 91; b++) {
    const code = String.fromCharCode(a, b);
    try { const n = names.of(code); if (n && n !== code) out[n] = code.toLowerCase(); } catch { /* not a region */ }
  }
  return out;
})();

// a small flag before the country name; nothing if the country isn't known or the image fails
function Flag({ country }) {
  const code = FLAG_NAMES[country] ?? REGIONS[country];
  const [failed, setFailed] = useState(false);
  if (!code || failed) return null;
  return <img className="pl-flag" src={`https://flagcdn.com/${code}.svg`} alt="" width="20" height="15" loading="lazy" onError={() => setFailed(true)} />;
}

export function Header({ p }) {
  const latest = p.values.at(-1);
  const facts = [
    ["Age", p.age != null ? <>{p.age}<small> years</small></> : null],
    ["Height", p.height_cm ? <>{p.height_cm}<small> cm</small></> : null],
    ["Foot", FOOT[p.foot] ?? null],
    ["Country", p.nationality ? <span className="pl-country"><Flag country={p.nationality} />{p.nationality}</span> : null],
    ["Shirt", p.shirt],
    ["Market value", latest ? <>{euros(latest.value_eur)}<small> {monthYear(latest.date)}</small></> : null],
    // end date from the newest Sportmonks squad snapshot; a dash when the club hasn't listed one
    ["Contract until", p.contract?.end ? <span title={`${p.contract.team}, checked ${dayMonthYear(p.contract.checked_on)}`}>{monthYear(p.contract.end)}</span> : null],
  ];
  return (
    <header className="pl-head">
      <Photo p={p} />
      <div className="pl-id">
        <h1 className="pl-name">{p.name}</h1>
        <p className="pl-sub">
          {p.club && <span className="pl-club"><ClubBadge team={p.club} />{p.club}</span>}
          {p.position && <span>{p.position}</span>}
        </p>
        <Availability p={p} />
      </div>
      <dl className="pl-facts">
        {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v ?? dash}</dd></div>)}
      </dl>
    </header>
  );
}

// seasons the player has, newest first, as a row of tabs with one underline that slides to the chosen season
export function SeasonPicker({ seasons, season, onPick }) {
  const [box, line] = useSlideTo(season, 8, 3);
  return (
    <div className="pl-seasons" role="group" aria-label="Season" ref={box}>
      {seasons.map(x => <button key={x} aria-pressed={x === season} onClick={() => onPick(x)}>{x}</button>)}
      <span className="pl-seasons-line" ref={line} aria-hidden="true" />
    </div>
  );
}

// Per 90 / Totals: an active-styled copy of the two labels sits on top, clipped to the chosen one,
// so its background and text colour move across together
function ValueToggle({ totals, onChange }) {
  const [box, on] = useSlideTo(totals);
  return (
    <div className="pl-toggle" role="group" aria-label="Show values" ref={box}>
      <button aria-pressed={!totals} onClick={() => onChange(false)}>Per 90</button>
      <button aria-pressed={totals} onClick={() => onChange(true)}>Totals</button>
      <div className="pl-toggle-on" ref={on} aria-hidden="true"><span>Per 90</span><span>Totals</span></div>
    </div>
  );
}

// the season's key numbers
export function Summary({ s }) {
  const t = s.summary, gk = s.position_group === "GK";
  const num = (v, d = 0) => (v == null ? dash : v.toFixed(d));
  const cells = [
    ["Appearances", t.appearances, `${t.starts} started`],
    ["Minutes", t.minutes.toLocaleString("en-GB"), t.minutes_share != null ? `${Math.round(t.minutes_share * 100)}% of his club's` : null],
    ...(gk
      ? [["Saves", num(t.saves)], ["Conceded", num(t.goals_conceded)]]
      : [["Goals", num(t.goals)], ["Assists", num(t.assists)], ["xG", num(t.xg, 1), "Expected goals"], ["xA", num(t.xa, 1), "Expected assists"]]),
    ["Rating", num(t.rating, 2), "Match average"],
    ["FPL points", num(t.fpl_points)],
    [<><i className="pl-card-ico y" aria-hidden="true" />Yellow cards</>, num(t.yellow_cards)],
    [<><i className="pl-card-ico r" aria-hidden="true" />Red cards</>, num(t.red_cards)],
  ];
  return (
    <dl className="pl-sum">
      {cells.map(([k, v, note], n) => (
        <div key={n}><dt>{k}</dt><dd>{v}</dd>{note && <small>{note}</small>}</div>
      ))}
    </dl>
  );
}

// stat names and the order they appear in within each category
const LABELS = {
  goals_per90: "Goals", xg_per90: "Expected goals (xG)", shots_total_per90: "Shots", shots_on_target_per90: "Shots on target",
  shot_accuracy_pct: "Shot accuracy", big_chances_missed_per90: "Big chances missed",
  assists_per90: "Assists", xa_per90: "Expected assists (xA)", key_passes_per90: "Key passes", chances_created_per90: "Chances created",
  big_chances_created_per90: "Big chances created", accurate_passes_per90: "Accurate passes", pass_accuracy_pct: "Pass accuracy",
  long_balls_won_per90: "Accurate long balls", long_ball_accuracy_pct: "Long ball accuracy", accurate_crosses_per90: "Accurate crosses",
  passes_in_final_third_per90: "Passes into the final third",
  touches_per90: "Touches", successful_dribbles_per90: "Successful dribbles", dribble_success_pct: "Dribble success",
  possession_lost_per90: "Possession lost", dispossessed_per90: "Dispossessed",
  tackles_per90: "Tackles", tackles_won_per90: "Tackles won", interceptions_per90: "Interceptions", clearances_per90: "Clearances",
  blocked_shots_per90: "Blocked shots", ball_recoveries_per90: "Recoveries", aerials_won_per90: "Aerial duels won",
  aerial_win_pct: "Aerial duels won %", duel_win_pct: "Duels won %", dribbled_past_per90: "Dribbled past",
  saves_per90: "Saves", save_pct: "Save percentage", saves_inside_box_per90: "Saves inside the box",
  goals_conceded_per90: "Goals conceded", good_high_claim_per90: "High claims", punches_per90: "Punches",
  fouls_per90: "Fouls committed", yellow_cards_per90: "Yellow cards",
};
const ORDER = Object.keys(LABELS);
const CATEGORIES = ["Shooting", "Passing", "Possession", "Defending", "Goalkeeping", "Discipline"];
const tier = pc => (pc >= 67 ? "pc-hi" : pc >= 34 ? "pc-mid" : "pc-lo");

// 89 -> "89th"
const nth = n => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");

// one stat: name, the number, and a bar filled to the percentile with the percentile at its end
function Bar({ b, totals, many }) {
  const rate = b.stat.endsWith("_pct");
  // the halfway line is the group's median; only per 90 (or a rate) is known for it, so Totals still shows that
  const median = b.median == null ? null : rate ? `${b.median.toFixed(1)}%` : `${b.median.toFixed(2)}${totals ? " per 90" : ""}`;
  const shown = totals ? b.total : b.value;
  const value = shown == null ? null
    : rate ? `${shown.toFixed(1)}%`
    : totals ? Math.round(shown).toLocaleString("en-GB") : shown.toFixed(2);
  const label = LABELS[b.stat];
  return (
    <li className="pc">
      <span className="pc-l">
        {label}
        {b.lower_is_better && <span className="pc-low" title="Lower is better"><ArrowDown size={12} strokeWidth={2.4} aria-hidden="true" /><span className="visually-hidden"> (lower is better)</span></span>}
      </span>
      {/* keyed on the toggle so the number remounts and sharpens in when Per 90 / Totals flips */}
      <span className="pc-v" key={totals ? "t" : "p"}>
        {value ?? <span className="pl-none">not recorded</span>}
        {totals && rate && b.parts && <small>{Math.round(b.parts[0])}/{Math.round(b.parts[1])}</small>}
      </span>
      {/* the fill stays mounted when a season has no percentile, so it glides to empty with the rest instead of remounting */}
      <span className={`pc-track${b.percentile == null ? " off" : ""}`} aria-hidden="true">
        <i className={b.percentile == null ? "" : tier(b.percentile)} style={{ "--w": (b.percentile ?? 0) / 100 }} />
        {b.percentile != null && median && <span className="pc-mid-hit"><span className="pc-tip">Median for {many}: <b>{median}</b></span></span>}
      </span>
      {b.percentile != null && <span className={`pc-n ${tier(b.percentile)}`}><span aria-hidden="true">{b.percentile}</span><span className="visually-hidden">, {nth(b.percentile)} percentile{median ? `, median ${median}` : ""}</span></span>}
    </li>
  );
}

// percentile bars against players in the same position that season, by category
export function Percentiles({ s }) {
  const [totals, setTotals] = useState(false);
  const [one, many] = GROUPS[s.position_group] ?? ["player", "players"];
  const size = s.bars.find(b => b.percentile != null)?.group_size ?? s.bars[0]?.group_size;
  const bars = s.bars.filter(b => LABELS[b.stat]).sort((a, b) => ORDER.indexOf(a.stat) - ORDER.indexOf(b.stat));
  return (
    <section className="mx-panel pl-card">
      <div className="pl-card-h">
        <h2>Season performance</h2>
        <ValueToggle totals={totals} onChange={setTotals} />
      </div>
      {s.ranked ? (
        <div className="pl-legend">
          <p>Each bar is a percentile: how he ranks among {size} {many} with enough minutes in {s.season}, from the worst (0) to the best (100), worked out per 90 minutes. The white line is the halfway mark.</p>
          <div className="pl-legend-scale" aria-hidden="true"><i className="pc-lo" /><i className="pc-mid" /><i className="pc-hi" /><span /></div>
          <div className="pl-legend-ticks" aria-hidden="true"><span>Bottom third</span><span>Halfway</span><span>Top third</span></div>
        </div>
      ) : (
        <p className="mx-muted pl-card-note">
          Not ranked: {s.current ? "a player is ranked once he's played 30% of his club's minutes this season" : `a ${one} needs 900 minutes in a season to be ranked`}. His numbers still show below.
        </p>
      )}
      <div className="pl-cats">
        {CATEGORIES.map(c => {
          const rows = bars.filter(b => b.category === c);
          if (!rows.length) return null;
          return (
            <div className="pl-cat" key={c}>
              <h3>{c}</h3>
              <ol>{rows.map(b => <Bar key={b.stat} b={b} totals={totals} many={many} />)}</ol>
            </div>
          );
        })}
      </div>
      <p className="mx-muted pl-card-note pl-key">“Not recorded” means Sportmonks didn't track that stat in {s.season}.</p>
    </section>
  );
}

// the season's matches, newest first; the score opens the match page

// "Show all" grows the table's height while the new rows fade in with a light stagger; closing reverses it
export function MatchLog({ s }) {
  const [all, setAll] = useState(false);
  const box = useRef(null), grownFrom = useRef(null);
  const rows = all ? s.matches : s.matches.slice(0, 10);

  // after "Show all" renders the extra rows, animate from the old height (or rows) to the new
  useLayoutEffect(() => {
    const el = box.current, start = grownFrom.current;
    grownFrom.current = null;
    if (!el) return;
    el.getAnimations().forEach(a => a.cancel()); // a finished collapse hands over to the shorter table
    if (start == null) return;
    const extra = [...el.querySelectorAll("tbody tr")].slice(10);
    if (reducedMotion()) { extra.forEach(tr => tr.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 150 })); return; }
    extra.forEach((tr, n) => tr.animate([{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 1, transform: "none" }],
      { duration: 220, delay: Math.min(n, 8) * 18, easing: EASE_OUT, fill: "backwards" }));
    el.animate([{ height: `${start}px`, overflow: "hidden" }, { height: `${el.offsetHeight}px`, overflow: "hidden" }], { duration: 260, easing: EASE_IN_OUT });
  }, [all]);

  // closing animates while the rows are still there, then drops them
  const toggle = () => {
    const el = box.current;
    if (!all) { grownFrom.current = el.offsetHeight; setAll(true); return; }
    const extra = [...el.querySelectorAll("tbody tr")].slice(10);
    const target = extra[0].getBoundingClientRect().top - el.getBoundingClientRect().top;
    if (reducedMotion()) { setAll(false); return; }
    const done = extra.map(tr => tr.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 180, easing: "ease", fill: "forwards" }).finished);
    done.push(el.animate([{ height: `${el.offsetHeight}px`, overflow: "hidden" }, { height: `${target}px`, overflow: "hidden" }], { duration: 220, easing: EASE_IN_OUT, fill: "forwards" }).finished);
    Promise.all(done).then(() => setAll(false), () => setAll(false));
  };

  if (!s.matches.length) return <p className="mx-muted">No Premier League minutes in {s.season}.</p>;
  return (
    <>
      <div className="pl-log-box" ref={box}>
      <table className="pl-log">
        <caption className="visually-hidden">{s.season} Premier League matches</caption>
        <thead>
          <tr>
            <th scope="col">Date</th><th scope="col">Opponent</th><th scope="col">Result</th>
            <th scope="col" title="Minutes">Min</th><th scope="col" title="Goals">G</th><th scope="col" title="Assists">A</th>
            <th scope="col" title="Sportmonks match rating">Rating</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(m => {
            const day = m.date ?? m.kickoff.slice(0, 10);
            const score = m.goals_for == null ? "–" : `${m.goals_for}–${m.goals_against}`;
            const href = m.venue === "H" ? matchUrl(m.club, m.opponent, m.date) : matchUrl(m.opponent, m.club, m.date);
            return (
              <tr key={m.kickoff}>
                <td className="pl-log-d">{dayMonth(day)}</td>
                <th scope="row"><span className="mx-club-row"><ClubBadge team={m.opponent} /><span>{m.opponent}</span><small>{m.venue === "H" ? "Home" : "Away"}</small></span></th>
                <td>
                  {m.linked
                    ? <a className={`pl-res ${m.result ?? ""}`} href={href} onClick={onLink} aria-label={`${{ W: "Won", D: "Drew", L: "Lost" }[m.result] ?? ""} ${score} ${m.venue === "H" ? "v" : "at"} ${m.opponent}, match page`}>{score}</a>
                    : <span className={`pl-res ${m.result ?? ""}`}>{score}</span>}
                </td>
                <td>{m.minutes}{!m.started && <small className="pl-sub-on" title="Came off the bench">sub</small>}</td>
                <td>{m.goals ?? "—"}</td>
                <td>{m.assists ?? "—"}</td>
                <td className="pl-log-r">{m.rating != null ? m.rating.toFixed(1) : <span className="pl-none" title="Not rated: usually a short spell off the bench">—</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      </div>
      {s.matches.length > 10 && (
        <button className="pl-more" aria-expanded={all} onClick={toggle}>{all ? "Show the last 10" : `Show all ${s.matches.length} matches`}</button>
      )}
    </>
  );
}

// a player's seasons grouped by club, one crest header per spell; a season split between two clubs
// shows as one row under both club names. Picking a season shows it on the rest of the page
export function Career({ p, season, onPick }) {
  const groups = p.seasons.filter(r => r.season_view).reduce((gs, r) => {
    const last = gs.at(-1);
    if (last && last.club === r.club) last.rows.push(r); else gs.push({ club: r.club, all: r.all_clubs, rows: [r] });
    return gs;
  }, []);
  return (
    <table className="pl-career">
      <caption className="visually-hidden">League seasons since 2020-21, grouped by club</caption>
      <thead>
        <tr>
          <th scope="col">Season</th><th scope="col" title="Appearances">Apps</th><th scope="col" title="Goals">G</th>
          <th scope="col" title="Assists">A</th><th scope="col" title="Average Sportmonks rating">Rating</th>
          <th scope="col" title="Transfermarkt value at season end">Value</th>
        </tr>
      </thead>
      {groups.map(g => (
        <tbody key={g.rows[0].season}>
          <tr className="pl-career-club">
            <th colSpan={6} scope="rowgroup"><span>{!g.all && <ClubBadge team={g.club} />}{g.all ? g.club.split(" -> ").join(", then ") : g.club}</span></th>
          </tr>
          {g.rows.map(r => (
            <tr key={r.season} className={r.season === season ? "on" : ""}>
              <td><button aria-pressed={r.season === season} onClick={() => onPick(r.season)}>{r.season}</button></td>
              <td>{r.appearances}</td>
              <td>{r.goals ?? "—"}</td>
              <td>{r.assists ?? "—"}</td>
              <td>{r.rating != null ? r.rating.toFixed(2) : "—"}</td>
              <td>{r.value_eur != null ? euros(r.value_eur) : <span className="pl-none" title="No Transfermarkt value for this season">—</span>}</td>
            </tr>
          ))}
        </tbody>
      ))}
    </table>
  );
}
