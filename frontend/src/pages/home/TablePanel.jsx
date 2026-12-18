import useExpandableTable from "../../helpers/useExpandableTable.js";
import { ChevronDown, ChevronRight } from "lucide-react";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import { onLink, teamUrl } from "../../helpers/nav.js";

const SHOWN = 6; // rows visible before expanding

// league table; expands to all teams, animating the height and fading the new rows in
export default function TablePanel({ table }) {
  const { wrap, expanded, rowsOpen, toggle } = useExpandableTable(SHOWN);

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
