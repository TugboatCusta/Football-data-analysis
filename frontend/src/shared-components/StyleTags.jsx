import Hint from "./Hint.jsx";
import useStyles, { LABELS, RULES, placeText } from "../helpers/styles.js";
import "./style-tags.css";

// where this club stands on the number behind a tag
function standing({ teams, average }, t, k) {
  const place = key => placeText(t[key + "_rank"], Object.keys(teams).length);
  const mean = key => Math.round(average[key]) + "%";
  if (k === "Possession") return `${Math.round(t.possession)}% possession, the ${place("possession")} in the league. Average ${mean("possession")}.`;
  if (k === "Mixed") return `${Math.round(t.possession)}% possession (average ${mean("possession")}), ${Math.round(t.long)}% long balls (average ${mean("long")}).`;
  if (k === "Crosses") return `${t.crosses.toFixed(1)} crosses per 100 passes, the ${place("crosses")} in the league. Average ${average.crosses.toFixed(1)}.`;
  return `${Math.round(t.long)}% of passes are long, the ${place("long")} in the league. Average ${mean("long")}.`;
}

// A club can have one tag for possession and one for passing, each with its own explanation. They all look the same,
// because no style is better than another. compact: fixture rows are tight, so "Possession-based" is cut short.
// full: the team page has room for crossing too. Shows nothing until the styles load, or when a club has none.
export default function StyleTags({ team, compact, full }) {
  const styles = useStyles();
  const t = styles?.teams[team];
  if (!t) return null;
  const { season, previous } = styles;
  return <span className="tags">{t.tags.filter(k => full || k !== "Crosses").map(k =>
    <Hint key={k} className={"tag" + (previous ? " old" : "")} tip={<>
      <strong>{LABELS[k]}</strong>
      <p>{RULES[k]}</p>
      <p className="hint-own">{team}: {standing(styles, t, k)}</p>
      <p>{previous ? `Based on last season, ${season}. This season is too young to judge.` : `Based on ${t.games} league matches.`}</p>
    </>}>
      <span className="visually-hidden">{team} style of play: </span>{compact && k === "Possession" ? k : LABELS[k]}
    </Hint>)}</span>;
}
