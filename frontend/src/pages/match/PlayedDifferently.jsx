import { Shuffle } from "lucide-react";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import "./played-differently.css";

// only the numbers that stood out get a mention
function sentence(x) {
  const parts = [];
  if (x.possession.flag) parts.push(`had much ${x.possession.value < x.possession.expected ? "less" : "more"} possession than expected`);
  if (x.long.flag) parts.push(`went long far ${x.long.value > x.long.expected ? "more" : "less"} often than expected`);
  const shape = x.formation && x.usual_formation && x.formation !== x.usual_formation
    ? ` They lined up ${x.formation} instead of their usual ${x.usual_formation}.` : "";
  return `${x.team} ${parts.join(" and ")}.${shape}`;
}

function Bars({ label, v }) {
  const max = Math.max(v.value, v.usual, v.expected);
  return <div className="df-stat">
    <h5>{label}</h5>
    {[["This match", v.value], ["Their usual", v.usual], ["Expected here", v.expected]].map(([name, n], i) =>
      <div key={name} className={!i && v.flag ? "on" : ""}><span>{name}</span><i aria-hidden="true"><u style={{ width: n / max * 100 + "%" }} /></i><b>{Math.round(n)}%</b></div>)}
  </div>;
}

// Shown only when a club's possession or long balls were far from what its style and the opponent's point to
export default function PlayedDifferently({ list }) {
  if (!list?.length) return null;
  return <section className="rp-block">
    <h3 className="mx-h df-title"><Shuffle size={16} aria-hidden="true" />Played differently</h3>
    {list.map(x => <div className="df-club" key={x.team}>
      <h4><ClubBadge team={x.team} />{sentence(x)}</h4>
      <div className="df-stats"><Bars label="Possession" v={x.possession} /><Bars label="Long balls, share of passes" v={x.long} /></div>
    </div>)}
    <p className="mx-muted">“Expected here” allows for both clubs’ usual style and who was at home. An early goal can also change how a team plays, so this may not have been the plan. Matches with a red card are left out.</p>
  </section>;
}
