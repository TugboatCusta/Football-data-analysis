import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { ChevronDown, ChevronRight } from "lucide-react";
import { EASE_IN_OUT, EASE_OUT, reducedMotion } from "../../helpers/motion.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import { onLink, teamUrl } from "../../helpers/nav.js";

const SHOWN = 6; // rows visible before expanding

// league table; expands to all teams, animating the height and fading the new rows in
export default function TablePanel({ table }) {
  const [expanded, setExpanded] = useState(false);
  const [rowsOpen, setRowsOpen] = useState(false);
  const wrap = useRef(null);

  const toggle = () => {
    const open = !expanded;
    setExpanded(open);
    const el = wrap.current;
    if (reducedMotion()) { setRowsOpen(open); return; }
    // start from the current height, so reversing mid-way carries on from where it is
    const h0 = el.offsetHeight;
    el.getAnimations().forEach(a => a.cancel());

    if (open) {
      const wasOpen = rowsOpen; // true when reversing a collapse: rows are still there, don't fade them again
      flushSync(() => setRowsOpen(true));
      el.animate([{ height: `${h0}px` }, { height: `${el.offsetHeight}px` }], { duration: 240, easing: EASE_OUT });
      if (!wasOpen) el.querySelectorAll("tr.extra").forEach((r, i) =>
        r.animate([{ opacity: 0, transform: "translateY(-6px)" }, { opacity: 1, transform: "none" }], { duration: 160, delay: Math.min(i, 5) * 16, easing: EASE_OUT, fill: "backwards" }));
    } else {
      // keep the rows while the height closes, then drop them
      const extra = [...el.querySelectorAll("tr.extra")].reduce((sum, r) => sum + r.offsetHeight, 0);
      el.animate([{ height: `${h0}px` }, { height: `${el.offsetHeight - extra}px` }], { duration: 260, easing: EASE_IN_OUT })
        .onfinish = () => setRowsOpen(false);
    }
  };

  // before the first results of the season
  if (!table.length) {
    return (
      <section className="panel">
        <div className="panel-h"><h2>Table</h2></div>
        <p className="panel-msg">The table appears after the first results.</p>
      </section>
    );
  }

  return (
    <section className="panel">
      <div className="panel-h">
        <h2>Table</h2>
        <a href="/league" onClick={onLink}>Full table<ChevronRight size={14} strokeWidth={2.2} aria-hidden="true" /></a>
      </div>
      <div className="tbl-wrap" id="table-rows" ref={wrap}>
        <table className={`tbl${rowsOpen ? " open" : ""}`}>
          <thead><tr><th>#</th><th>Team</th><th>GD</th><th>Pts</th><th>Form</th></tr></thead>
          <tbody>
            {table.map((r, i) => (
              <tr key={r.team} className={i >= SHOWN ? "extra" : undefined}>
                <td>{r.position}</td>
                <td><a className="team" href={teamUrl(r.team)} onClick={onLink}><ClubBadge team={r.team} /><span className="nm">{r.team}</span></a></td>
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
