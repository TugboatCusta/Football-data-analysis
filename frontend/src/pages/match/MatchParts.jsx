import { ArrowLeft, ArrowRight } from "lucide-react";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import { pairColours } from "../../helpers/clubColours.js";
import { kickTime, longDay, shortDay, tzLabel } from "../../helpers/time.js";
import { matchUrl, onLink, teamUrl } from "../../helpers/nav.js";
import { percentages } from "../../helpers/predictions.js";

// building blocks for the match page; each takes the /match response (m) or a piece of it

const ordinal = n => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] ?? "th");
const shortDate = d => shortDay(d + "T12:00:00");

// the big middle of the header: the score once played, the kick-off time before
export function Centre({ m }) {
  return m.finished
    ? <span className="mx-score">{m.score[0]}<i>–</i>{m.score[1]}</span>
    : <span className="mx-time">{kickTime(m.kickoff)}</span>;
}

// gameweek (or, for an earlier season, the season) and date under the header
export const When = ({ m }) =>
  <>{m.gameweek ? `Gameweek ${m.gameweek}` : `Premier League ${m.season}`} · {longDay(m.kickoff)}{m.finished ? " · Full time" : ` · times in ${tzLabel}`}</>;

// a team name with its crest, as a column (header) or a row (lists)
export function Club({ name, big }) {
  return <a href={teamUrl(name)} onClick={onLink} className={big ? "mx-club" : "mx-club-row"}>
    {big ? <span className="mx-crest"><ClubBadge team={name} /></span> : <ClubBadge team={name} />}
    <span className={big ? "mx-name" : undefined}>{name}</span>
  </a>;
}

// league position and points
export const TableLine = ({ t }) =>
  <>{t.position ? `${ordinal(t.position)} · ${t.points} pts` : "Not in the table yet"}</>;

// the Genie's three chances with the bar; the most likely result is bright
export function Chances({ p }) {
  const display = percentages(p);
  const rows = [
    { key: "H", short: "Home", value: p.home_win },
    { key: "D", short: "Draw", value: p.draw },
    { key: "A", short: "Away", value: p.away_win },
  ];
  return (
    <div className="mx-chances">
      <div className="cbar" aria-hidden="true">
        {rows.map(o => <span key={o.key} className={o.key === p.pick ? "on" : ""} style={{ flexGrow: o.value }} />)}
      </div>
      <dl>
        {rows.map((o, i) => <div key={o.key} className={o.key === p.pick ? "on" : ""}><dt>{o.short}</dt><dd>{display[i]}%</dd></div>)}
      </dl>
    </div>
  );
}

// each team's last five as a row of score tiles, oldest to latest, opponent crest under each score;
// hovering or focusing a tile shows its date, and clicking opens that match's page
export function FormStrip({ m }) {
  return (
    <div className="mx-fs">
      {[m.home, m.away].map(t => (
        <div className="mx-fs-team" key={t.name}>
          <Club name={t.name} />
          {t.last_five.length ? (
            <ol className="mx-fs-row">
              {t.last_five.map(r => (
                <li key={r.date}>
                  <a href={r.venue === "H" ? matchUrl(t.name, r.opponent, r.date) : matchUrl(r.opponent, t.name, r.date)} onClick={onLink}
                    aria-label={`${{ W: "Won", D: "Drew", L: "Lost" }[r.result]} ${r.goals_for}–${r.goals_against} ${r.venue === "H" ? "v" : "at"} ${r.opponent}, ${longDay(r.date + "T12:00:00")}`}>
                    {/* shows on hover or keyboard focus */}
                    <span className="mx-fs-tip" aria-hidden="true"><b>{longDay(r.date + "T12:00:00")}</b>{r.venue === "H" ? "v" : "at"} {r.opponent}</span>
                    <span className={`mx-fs-sc ${r.result}`} aria-hidden="true">{r.goals_for}–{r.goals_against}</span>
                    <span className="mx-fs-opp" aria-hidden="true"><ClubBadge team={r.opponent} /><span>{r.venue}</span></span>
                  </a>
                </li>
              ))}
            </ol>
          ) : <p className="mx-muted">No earlier Premier League matches.</p>}
        </div>
      ))}
      <p className="mx-fs-key" aria-hidden="true"><span><ArrowLeft size={12} strokeWidth={2.2} />Oldest</span><span>Latest<ArrowRight size={12} strokeWidth={2.2} /></span></p>
    </div>
  );
}

// recent meetings: a rivalry summary (wins, draws, goals) over a split bar, then each meeting as a result row
export function Meetings({ m }) {
  const h = m.home.name, a = m.away.name, games = m.meetings;
  if (!games.length) return <p className="mx-muted">No previous meetings in this selection.</p>;
  // goals and results from the home team's side of this fixture, whichever ground each meeting was at
  let w = 0, d = 0, l = 0, gh = 0, ga = 0, both = 0;
  games.forEach(g => {
    const hf = g.home_team === h ? g.home_goals : g.away_goals, af = g.home_team === h ? g.away_goals : g.home_goals;
    gh += hf; ga += af;
    if (hf && af) both++;
    if (hf > af) w++; else if (hf === af) d++; else l++;
  });
  const [hc, ac] = pairColours(h, a);
  return (
    <div className="h2h">
      <div className="h2h-sum" style={{ "--hc": hc, "--ac": ac }}>
        <div className="h2h-team"><ClubBadge team={h} /><span><b>{w}</b>{w === 1 ? "win" : "wins"}</span></div>
        <div className="h2h-draw"><b>{d}</b>{d === 1 ? "draw" : "draws"}</div>
        <div className="h2h-team away"><span><b>{l}</b>{l === 1 ? "win" : "wins"}</span><ClubBadge team={a} /></div>
        <div className="h2h-bar" role="img" aria-label={`Last ${games.length} meetings: ${h} ${w} wins, ${d} draws, ${a} ${l} wins`}>
          {w > 0 && <i className="hw" style={{ flexGrow: w }} />}
          {d > 0 && <i className="dr" style={{ flexGrow: d }} />}
          {l > 0 && <i className="aw" style={{ flexGrow: l }} />}
        </div>
        <p className="h2h-facts">
          <span>Last {games.length} meetings</span>
          <span>Goals {h} {gh}, {a} {ga}</span>
          <span>Both scored in {both} of {games.length}</span>
        </p>
      </div>
      <ol className="h2h-list">
        {games.map(g => {
          const win = g.home_goals > g.away_goals ? "h" : g.home_goals < g.away_goals ? "a" : "";
          return (
            <li key={g.date}>
              <span className="h2h-dt">{shortDate(g.date)} {g.date.slice(0, 4)}</span>
              <span className={`h2h-side h${win === "h" ? " won" : ""}`}><span className="h2h-nm">{g.home_team}</span><ClubBadge team={g.home_team} /></span>
              <a className="h2h-sc" onClick={onLink} href={matchUrl(g.home_team,g.away_team,g.date)} aria-label={`${g.home_team} ${g.home_goals}–${g.away_goals} ${g.away_team}, ${g.date}`}>{g.home_goals}–{g.away_goals}</a>
              <span className={`h2h-side a${win === "a" ? " won" : ""}`}><ClubBadge team={g.away_team} /><span className="h2h-nm">{g.away_team}</span></span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

// played matches: each stat as a pair of bars meeting in the middle
const STAT_ROWS = [
  ["xg", "Expected goals (xG)"], ["shots", "Shots"], ["shots_on_target", "Shots on target"],
  ["corners", "Corners"], ["fouls", "Fouls"], ["yellow_cards", "Yellow cards"], ["red_cards", "Red cards"],
];
export function StatsCompare({ m, compact = false }) {
  if (!m.stats) return <p className="mx-muted">{m.finished ? "Match stats aren't in yet." : "Match stats show here once the game is played."}</p>;
  return (
    <div className="mx-stats">
      {STAT_ROWS.slice(0,compact ? 4 : undefined).map(([k, label]) => {
        const [a, b] = m.stats[k];
        if (a == null || b == null) return <div className="mx-stat" key={k}><span>—</span><span className="mx-stat-l">{label} (not recorded)</span><span>—</span></div>;
        const tot = a + b || 1;
        return (
          <div className="mx-stat" key={k}>
            <span className={a > b ? "lead" : ""}>{a}</span>
            <span className="mx-stat-l">{label}</span>
            <span className={b > a ? "lead" : ""}>{b}</span>
            <span className="mx-stat-bar" aria-hidden="true"><i className={a > b ? "lead" : ""} style={{ width: `${(a / tot) * 100}%` }} /><i className={b > a ? "lead" : ""} style={{ width: `${(b / tot) * 100}%` }} /></span>
          </div>
        );
      })}
    </div>
  );
}
