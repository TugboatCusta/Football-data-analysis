import { memo } from "react";
import { ChevronRight, Sparkles } from "lucide-react";
import { matchUrl, onLink, teamUrl } from "../../helpers/nav.js";
import RecentForm from "../../shared-components/RecentForm.jsx";
import { kickTime, shortDay, tzLabel } from "../../helpers/time.js";
import useStyles from "../../helpers/styles.js";
import StyleTags from "../../shared-components/StyleTags.jsx";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import { percentages } from "../../helpers/predictions.js";

export function Score({ match }) {
  return match.finished ? match.home_goals + " – " + match.away_goals : kickTime(match.kickoff);
}

const labels = ["Home", "Draw", "Away"];

export function Chances({ prediction, expanded }) {
  if (!prediction) return null;
  const values = [prediction.home_win, prediction.draw, prediction.away_win];
  const best = values.indexOf(Math.max(...values));
  const bar = <span className="mh-segments" aria-hidden="true">
    {values.map((value, i) => <i key={labels[i]} className={i === best ? "mh-best" : ""} style={{flex: value}} />)}
  </span>;
  const numbers = percentages(prediction).map((value, i) => (
    <span key={labels[i]} className={i === best ? "mh-green" : ""}>
      {!expanded && <span className="visually-hidden">{labels[i]} </span>}
      {value}%
    </span>
  ));
  if (!expanded) return <><span className="mh-nums">{numbers}</span>{bar}</>;
  return <div className="mh-part">
    <h3><Sparkles size={17} aria-hidden />Genie prediction</h3>
    {bar}
    <div className="mh-big">
      {labels.map((label, i) => <div key={label}><small>{label}</small><b>{numbers[i]}</b></div>)}
    </div>
  </div>;
}

function Club({ team, side }) {
  return <a href={teamUrl(team)} onClick={onLink}>
    <ClubBadge team={team} /><strong>{team}</strong><small>{side}</small>
  </a>;
}

// both clubs' tags with the two numbers behind them; left out until a club has played enough to have any
function Styles({ teams }) {
  const styles = useStyles();
  if (!teams.some(team => styles?.teams[team])) return null;
  const { average, season, previous } = styles;
  return <div className="mh-part">
    <h3>Style of play</h3>
    <div className="mh-styles">{teams.map(team => {
      const t = styles.teams[team];
      return <div key={team}>{t ? <><StyleTags team={team} /><small><span>{Math.round(t.possession)}% possession</span><span>{Math.round(t.long)}% long balls</span></small></>
        : <small>No Premier League style yet</small>}</div>;
    })}</div>
    <small className="mh-mean">{previous && `Based on last season, ${season}. `}League average: {Math.round(average.possession)}% possession, {Math.round(average.long)}% long balls</small>
  </div>;
}

// Expanding one mobile row leaves the other fixtures' previews unchanged.
export default memo(function MatchPreview({ match, prediction, table }) {
  const {home_team: home, away_team: away, finished} = match;
  const teams = [home, away];
  const forms = teams.map(team => table.find(row => row.team === team));
  return <div className="mh-box mh-detail">
    <div className="mh-line mh-sidehead">
      <b>{finished ? "Match result" : "Match preview"}</b>{shortDay(match.kickoff)}
    </div>
    <div className="mh-clubs">
      <Club team={home} side="Home" />
      <div className="mh-time"><Score match={match} /><small>{finished ? "Full time" : tzLabel}</small></div>
      <Club team={away} side="Away" />
    </div>
    <Chances prediction={prediction} expanded />
    {!finished && <Styles teams={teams} />}
    {!finished && forms.every(row => row?.form) && <div className="mh-part">
      <div className="mh-line"><h3>Recent form</h3><small>Latest on right</small></div>
      {teams.map((team, i) => <div key={team} className="mh-line mh-formrow">
        <a href={teamUrl(team)} onClick={onLink}>{team}</a>
        <RecentForm row={forms[i]} />
      </div>)}
    </div>}
    <a className="mh-cta" href={matchUrl(home, away)} onClick={onLink}>
      Open match {finished ? "report" : "preview"}<ChevronRight size={18} aria-hidden />
    </a>
  </div>;
});
