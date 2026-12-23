import Hint from "../../shared-components/Hint.jsx";
import { STATS, STYLES, basis, figure, headline, tagBasis, wingLine } from "../../helpers/archetypes.js";
import "../../shared-components/style-tags.css";
import "./playing-style.css";

// the tag under his name; dashed when it's from an earlier season. A style this version doesn't know is left out
export function StyleTag({ style }) {
  const known = style && STYLES[style.tag];
  if (!known) return null;
  return (
    <div className="tags">
      <Hint className={"tag" + (style.current ? "" : " old")} tip={<><strong>{known[0]}</strong><p>{known[1]}</p><p>{tagBasis(style)}</p></>}>
        <span className="visually-hidden">Playing style: </span>{known[0]}
      </Hint>
    </div>
  );
}

// what kind of player he was in the chosen season, with the numbers that earned the tag
export default function PlayingStyle({ p, s }) {
  const [title, about] = headline(p, s);
  const reasons = s.style.reasons ?? [];
  const wing = wingLine(p.foot, s.style.wing), foot = basis(s);
  return (
    <section className="mx-panel">
      <div className="pl-card-h"><h2>Playing style</h2></div>
      <div className="ps">
        <div className="ps-about"><h3>{title}</h3><p>{about}</p></div>
        {reasons.length > 0 && (
          <dl className="ps-figs">
            {reasons.map(r => (
              <div key={r.stat}><dt>{STATS[r.stat][0]}</dt><dd>{figure(r.stat, r.value)}</dd><dd>average {figure(r.stat, r.average)}</dd></div>
            ))}
          </dl>
        )}
        {wing && <p>{wing}</p>}
        {foot && <p className="ps-foot">{foot}</p>}
      </div>
    </section>
  );
}
