import Formation from "./Formation.jsx";
import Game from "./Game.jsx";
import Numbers from "./Numbers.jsx";
import StyleMap from "./StyleMap.jsx";
import { LABELS, TAGS, cap, placeText } from "../../../helpers/styles.js";
import { headline } from "./headline.js";
import "./style.css";

// what else stands out, strongest evidence first; a club with nothing unusual gets none of these
function extras(t, average, clubs) {
  const list = [], low = clubs - 2;
  if (t.tags.includes("Crosses")) list.push(["Crosses a lot", `${cap(placeText(t.crosses_rank, clubs))} in the league: ${t.crosses.toFixed(1)} per 100 passes. League average ${average.crosses.toFixed(1)}.`]);
  if (t.extra_long_rank && t.extra_long_rank <= 4) list.push(["Longer than you’d expect", "They go long more than most teams with this much possession."]);
  if (t.extra_long_rank >= low - 1) list.push(["Shorter than you’d expect", "They go long less than most teams with this much possession."]);
  if (t.aerials_rank && t.aerials_rank <= 3) list.push(["Lots of aerial duels", "Their matches have more contests in the air than almost anyone’s."]);
  if (t.aerials_rank >= low) list.push(["Few aerial duels", "Their matches have fewer contests in the air than almost anyone’s."]);
  if (t.crosses_rank >= low) list.push(["Few crosses", "They cross less often than almost anyone, for the passes they make."]);
  return list.slice(0, 2);
}

function Results({ d, styles }) {
  return <section className="rp-block">
    <h3>How they’ve done against each style</h3>
    {TAGS.map(k => {
      const list = d.matches.filter(m => styles.teams[m.opponent]?.tags.includes(k));
      const n = r => list.filter(m => Math.sign(m.scored - m.conceded) === r).length;
      return <div className="sp-vs" key={k}>
        <strong>{LABELS[k]}</strong>
        <div className="sp-games">{list.map(m => <Game key={m.date} team={d.team} m={m} />)}</div>
        <span>{list.length ? `${n(1)} won, ${n(0)} drawn, ${n(-1)} lost` : "Not played yet"}</span>
      </div>;
    })}
    <p className="mx-muted">This season, oldest first, by each opponent’s {styles.previous ? "style last season" : "current style"}. Opponents with two tags count in both rows. Too few matches to say a style suits them.</p>
  </section>;
}

// The Style of play tab. d is /team/style for this club, styles is /styles for the whole league.
export default function StyleTab({ d, styles }) {
  const t = styles.teams[d.team], { average, previous, season } = styles;
  const clubs = Object.keys(styles.teams).length;
  const facts = t && [
    [`${Math.round(t.possession)}% possession`, `${cap(placeText(t.possession_rank, clubs))} of the ${clubs} clubs. League average ${Math.round(average.possession)}%.`],
    [`1 in ${Math.round(100 / t.long)} passes is long`, `${cap(placeText(t.long_rank, clubs))} of the ${clubs} clubs. League average 1 in ${Math.round(100 / average.long)}.`],
    ...extras(t, average, clubs),
  ];
  return <div className="sp">
    {t ? <div className="sp-top">
      <section>
        <h2>Style of play</h2>
        <p className="sp-answer">{headline(d.team, t.tags)}</p>
        <ul className="sp-facts">{facts.map(([a, b]) => <li key={a}><strong>{a}</strong><span>{b}</span></li>)}</ul>
        <p className="mx-muted">{previous ? `Based on last season, ${season}, until every club has played 10 matches.` : `Based on ${t.games} league matches.`}</p>
      </section>
      <section>
        <h3>Where they fit</h3>
        <StyleMap styles={styles} team={d.team} />
        <p className="mx-muted">Crests that would overlap are moved slightly apart.</p>
      </section>
    </div> : <section>
      <h2>Style of play</h2>
      <p>{d.matches.length ? "Not enough Premier League matches yet to judge their style." : "No Premier League matches this season."}</p>
    </section>}
    <Formation d={d} />
    {d.matches.length > 0 && styles.season && <Results d={d} styles={styles} />}
    <Numbers key={d.team} styles={styles} t={t} seasons={d.seasons} />
  </div>;
}
