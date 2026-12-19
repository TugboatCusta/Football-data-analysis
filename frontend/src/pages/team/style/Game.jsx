import ClubBadge from "../../../shared-components/ClubBadge.jsx";
import { matchUrl } from "../../../helpers/nav.js";
import { dayMonthYear } from "../../../helpers/time.js";
import Hint from "../../../shared-components/Hint.jsx";

// one past match as a W/D/L square, with the score in its pop-up
export default function Game({ team, m }) {
  const r = m.scored > m.conceded ? "W" : m.scored < m.conceded ? "L" : "D";
  const word = { W: "Won", D: "Drew", L: "Lost" }[r];
  const [h, a] = m.home ? [team, m.opponent] : [m.opponent, team];
  const [hg, ag] = m.home ? [m.scored, m.conceded] : [m.conceded, m.scored];
  const card = <div className="gm">
    <div className="gm-top"><b>{word}</b><time dateTime={m.date}>{dayMonthYear(m.date)}</time></div>
    <div className="gm-score"><span><ClubBadge team={h} />{h}</span><strong>{hg}–{ag}</strong><span><ClubBadge team={a} />{a}</span></div>
    <small>Click for the match report</small>
  </div>;
  return <Hint wide className={r} href={matchUrl(h, a, m.date)} tip={card}
    label={`${word}, ${h} ${hg}–${ag} ${a}, ${dayMonthYear(m.date)}. Match report`}>{r}</Hint>;
}
