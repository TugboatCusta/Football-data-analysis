import { euros } from "../../helpers/api.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

// "2026-06-03" -> "June 2026"
const monthYear = iso => new Date(iso).toLocaleDateString("en-GB", { month: "long", year: "numeric" });

// highest market values; undervalued and overvalued picks come later from the transfer model
export default function TransferValuesPanel({ values }) {
  const { players } = values;
  const asOf = players[0]?.value_date;
  return (
    <section className="panel">
      <div className="panel-h"><h2>Transfer value</h2></div>
      <p className="note">Highest market values, Transfermarkt{asOf ? `, ${monthYear(asOf)}` : ""}. Undervalued and overvalued picks arrive with the transfer model.</p>
      <ol className="vals">
        {players.map((p, i) => (
          <li key={p.player_name}>
            <div className="val">
              <span className="rank">{i + 1}</span>
              <ClubBadge team={p.club} />
              <span className="who"><b>{p.player_name}</b><span>{p.club}</span></span>
              <span className="eur">{euros(p.value_eur)}</span>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
