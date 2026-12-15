import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { ChevronDown } from "lucide-react";
import { reducedMotion } from "../../helpers/time.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

const SHOWN = 6; // rows visible before expanding
const EASE_OUT = "cubic-bezier(.16,1,.3,1)";

// league table; expands to all teams, animating the height and fading the new rows in
export default function TablePanel({ table, style }) {
  const [expanded, setExpanded] = useState(false);
  const [rowsOpen, setRowsOpen] = useState(false);
  const wrap = useRef(null);

  const toggle = () => {
    const open = !expanded;
    setExpanded(open);
    const el = wrap.current;
    if (reducedMotion()) { setRowsOpen(open); return; }
    el.getAnimations().forEach(a => a.cancel());

    if (open) {
      const h0 = el.offsetHeight;
      flushSync(() => setRowsOpen(true));
      el.animate([{ height: `${h0}px` }, { height: `${el.offsetHeight}px` }], { duration: 520, easing: EASE_OUT });
      el.querySelectorAll("tr.extra").forEach((r, i) =>
        r.animate([{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 1, transform: "none" }], { duration: 300, delay: 60 + i * 22, easing: "ease-out", fill: "backwards" }));
    } else {
      // keep the rows while the height closes, then drop them
      const hOpen = el.offsetHeight;
      const extra = [...el.querySelectorAll("tr.extra")].reduce((sum, r) => sum + r.offsetHeight, 0);
      el.animate([{ height: `${hOpen}px` }, { height: `${hOpen - extra}px` }], { duration: 420, easing: "cubic-bezier(.4,0,.2,1)" })
        .onfinish = () => setRowsOpen(false);
    }
  };

  // before the first results of the season
  if (!table.length) {
    return (
      <section className="panel" style={style}>
        <div className="panel-h"><h2>Table</h2></div>
        <p className="panel-msg">The table appears after the first results.</p>
      </section>
    );
  }

  return (
    <section className="panel" style={style}>
      <div className="panel-h"><h2>Table</h2></div>
      <div className="tbl-wrap" id="table-rows" ref={wrap}>
        <table className={`tbl${rowsOpen ? " open" : ""}`}>
          <thead><tr><th>#</th><th>Team</th><th>GD</th><th>Pts</th><th>Form</th></tr></thead>
          <tbody>
            {table.map((r, i) => (
              <tr key={r.team} className={i >= SHOWN ? "extra" : undefined}>
                <td>{r.position}</td>
                <td><a className="team" href="#" title={r.team}><ClubBadge team={r.team} /><span className="nm">{r.team}</span></a></td>
                <td>{r.goal_difference > 0 ? `+${r.goal_difference}` : r.goal_difference}</td>
                <td className="pts">{r.points}</td>
                <td>
                  <span className="form" role="img" aria-label={`Last ${(r.form ?? "").length}: ${(r.form ?? "").split("").join(" ")}`}>
                    {[...(r.form ?? "")].map((x, k) => <b key={k} className={x} />)}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="tbl-foot">
        <button className="tbl-toggle" aria-expanded={expanded} aria-controls="table-rows" onClick={toggle}>
          <span>{expanded ? "Collapse" : "Expand"}</span>
          <ChevronDown size={16} strokeWidth={2.4} aria-hidden="true" />
        </button>
      </div>
    </section>
  );
}
