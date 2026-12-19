import { useId, useState } from "react";
import { ChevronDown } from "lucide-react";
import Hint from "../../../shared-components/Hint.jsx";
import { LABELS, cap, placeText } from "../../../helpers/styles.js";

const MEASURES = [
  { key: "possession", label: "Possession", unit: "%",
    about: "How much of the match a team has the ball, on average. 50% is an even share." },
  { key: "long", label: "Long balls", unit: "%",
    about: "How many of a team’s passes are hit long, out of every 100. A higher number means a more direct style." },
  { key: "crosses", label: "Crosses per 100 passes", unit: "",
    about: "A cross is a ball played into the box from out wide. Counting them per 100 passes is fairer, because some teams pass far more than others." },
  { key: "aerials", label: "Aerial duels per match", unit: "",
    about: "Two players going for the same ball in the air. This counts both teams, so it shows how much of a team’s matches is fought in the air." },
];

export default function Numbers({ styles: { teams, average, previous, season }, t, seasons }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const all = Object.values(teams);
  // bars run from the league's lowest to its highest; a number with gaps is left out
  const measures = t ? MEASURES.filter(m => t[m.key] != null && average[m.key] != null).map(m => {
    const values = all.map(c => c[m.key]).filter(v => v != null), low = Math.min(...values), high = Math.max(...values);
    return { ...m, mean: average[m.key], at: v => (v - low) / (high - low || 1) * 100 };
  }) : [];
  return <section className={"rp-block nm" + (open ? " open" : "")}>
    <h3><button type="button" className="nm-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen(o => !o)}>
      All the numbers<ChevronDown size={20} aria-hidden="true" /></button></h3>
    <div className="nm-body" id={id} inert={!open}><div>
      {measures.length > 0 && <>
      <h4>{previous ? `Last season, ${season}` : "This season"}</h4>
      <ul className="nm-list">{measures.map((m, i) =>
        <li key={m.key} style={{ "--i": i }}>
          <div className="nm-name"><span>{m.label}<Hint className="nm-q" label={`What does “${m.label}” mean?`} tip={<><strong>{m.label}</strong><p>{m.about}</p></>}>?</Hint></span><small>{cap(placeText(t[m.key + "_rank"], all.length))}</small></div>
          <div className="nm-bar" aria-hidden="true"><span><i style={{ width: Math.max(3, m.at(t[m.key])) + "%" }} /></span><u style={{ left: m.at(m.mean) + "%" }} /></div>
          <b>{t[m.key].toFixed(1)}{m.unit}</b>
          <div className="nm-mean"><small>League average</small>{m.mean.toFixed(1)}{m.unit}</div>
        </li>)}</ul>
      <p className="mx-muted">Bars run from the league’s lowest to its highest. The white line is the league average.</p>
      </>}

      <h4>Past seasons</h4>
      <ul className="nm-past">{seasons.map(s => <li key={s.season}>
        <strong>{s.season}</strong>
        {s.tags ? <>
          <span className="tags">{s.tags.map(k => <span className="tag" key={k}>{LABELS[k]}</span>)}</span>
          <small>{Math.round(s.possession)}% possession · {Math.round(s.long)}% long balls (average {Math.round(s.long_average)}%)</small>
        </> : <span className="mx-muted">Long balls weren’t recorded properly</span>}
      </li>)}</ul>
      {!seasons.length && <p className="mx-muted">No earlier Premier League seasons since 2020–21.</p>}
    </div></div>
  </section>;
}
