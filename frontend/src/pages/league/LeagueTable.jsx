import { dayMonthYear, shortDay, kickTime } from "../../helpers/time.js";
import { matchUrl, onLink, teamUrl } from "../../helpers/nav.js";
import { useSlideTo } from "../../helpers/useSlideTo.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

const VIEWS = [["all", "All"], ["home", "Home"], ["away", "Away"], ["last5", "Last 5"]];
const RESULT = { W: "Won", D: "Drew", L: "Lost" };

// where each place leads; only on the full-season table, where the places mean something
const zone = pos => (pos <= 4 ? "cl" : pos === 5 ? "el" : pos >= 18 ? "rel" : "");

// All / Home / Away / Last 5 as pills; a highlighted copy slides to the chosen one (same build as Per 90 / Totals)
function ViewPills({ view, onView }) {
  const [box, on] = useSlideTo(view);
  return (
    <div className="pl-toggle lg-views" role="group" aria-label="Table" ref={box}>
      {VIEWS.map(([k, label]) => <button key={k} aria-pressed={k === view} onClick={() => onView(k)}>{label}</button>)}
      <div className="pl-toggle-on" ref={on} aria-hidden="true">{VIEWS.map(([k, label]) => <span key={k}>{label}</span>)}</div>
    </div>
  );
}

// the full table: results, form (newest on the right, underlined) and, this season, each team's next opponent
export default function LeagueTable({ rows, season, current, view, onView, highlight }) {
  const zones = view === "all";
  const cut = rows.filter(r => r.deducted);
  return (
    <section className="mx-panel lg-card">
      <div className="lg-card-h">
        <ViewPills view={view} onView={onView} />
      </div>
      {!rows.length ? <p className="mx-muted lg-note">The table appears after the first results.</p> : (
        <table className="lg-tbl">
          <caption className="visually-hidden">Premier League {season}, {VIEWS.find(([k]) => k === view)[1]}</caption>
          <thead>
            <tr>
              <th scope="col">#</th><th scope="col">Team</th>
              <th scope="col" title="Played">PL</th><th scope="col" className="lg-wdl" title="Won">W</th>
              <th scope="col" className="lg-wdl" title="Drawn">D</th><th scope="col" className="lg-wdl" title="Lost">L</th>
              <th scope="col" className="lg-gfa" title="Goals for and against">+/-</th><th scope="col" title="Goal difference">GD</th>
              <th scope="col" title="Points">PTS</th>
              <th scope="col" className="lg-form-h">Form</th>
              {current && <th scope="col" className="lg-next">Next</th>}
            </tr>
          </thead>
          <tbody>
            {rows.map(r => {
              const form = r.form ?? "";
              return (
                <tr key={r.team} data-selected={r.team===highlight || undefined} className={zones ? zone(r.position) : undefined}>
                  <td className="lg-pos">{r.position}</td>
                  <th scope="row"><a className="lg-team" href={teamUrl(r.team)} onClick={onLink}><ClubBadge team={r.team} /><span className="nm">{r.team}</span></a></th>
                  <td>{r.played}</td>
                  <td className="lg-wdl">{r.won}</td><td className="lg-wdl">{r.drawn}</td><td className="lg-wdl">{r.lost}</td>
                  <td className="lg-gfa">{r.goals_for}-{r.goals_against}</td>
                  <td>{r.goal_difference > 0 ? `+${r.goal_difference}` : r.goal_difference}</td>
                  <td className="lg-pts">{r.points}{r.deducted ? <sup title={`${r.deducted} points deducted`}>*</sup> : null}</td>
                  <td className="lg-form-c">
                    <span className="lg-form" role="group" aria-label="Recent matches, oldest first">
                      {[...form].map((x, k) => {
                        const game = r.form_matches?.[k];
                        const badge = <b className={`${x}${k === form.length - 1 ? " last" : ""}`}>{x}</b>;
                        if (!game) return <span key={k} title={RESULT[x]}>{badge}</span>;
                        const { home, opponent, gf, ga, date } = game;
                        const [host, guest, h, a] = home ? [r.team, opponent, gf, ga] : [opponent, r.team, ga, gf];
                        const score = `${host} ${h}–${a} ${guest}`;
                        return (
                          <a key={date} href={matchUrl(host, guest, date)} onClick={onLink}
                            aria-label={`${r.team} ${RESULT[x].toLowerCase()}, ${score}, ${date}`}>
                            {badge}
                            <span className="lg-form-tip" aria-hidden="true">
                              <time dateTime={date}>{dayMonthYear(date)}</time>
                              <strong>{score}</strong>
                            </span>
                          </a>
                        );
                      })}
                    </span>
                  </td>
                  {current && (
                    <td className="lg-next">
                      {r.next && (
                        <a href={matchUrl(r.next.home, r.next.away)} onClick={onLink} aria-label={`Next: ${r.next.opponent}, ${r.next.home === r.team ? "home" : "away"}, match page`}>
                          <ClubBadge team={r.next.opponent} />
                          <span className="lg-form-tip" aria-hidden="true">
                            <time dateTime={r.next.kickoff || undefined}>
                              {r.next.kickoff ? `${shortDay(r.next.kickoff)} · ${kickTime(r.next.kickoff)}` : "Kick-off to be confirmed"}
                            </time>
                            <strong>{r.next.home} v {r.next.away}</strong>
                          </span>
                        </a>
                      )}
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <div className="lg-foot">
        {zones && rows.length > 0 && (
          <ul className="lg-legend">
            <li><i className="cl" />Champions League</li><li><i className="el" />Europa League</li><li><i className="rel" />Relegation</li>
          </ul>
        )}
        {zones && cut.map(r => <p key={r.team} className="mx-muted lg-note">* {r.team}: {r.deducted} points deducted.</p>)}
      </div>
    </section>
  );
}
