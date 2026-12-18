import { estimate, euros, mixedSignal, roundEstimate } from "../../helpers/api.js";
import { dayMonthYear } from "../../helpers/time.js";
import "./value.css";

// "+9%" / "−7%" against his current price
// worked out from the rounded estimate, so the figure and its change always agree
const change = (value, price) => {
  const pct = Math.round(100 * (roundEstimate(value) / price - 1));
  return pct === 0 ? "no real change" : `${pct > 0 ? "+" : "−"}${Math.abs(pct)}%`;
};

// the latest season the forecast was checked on, for the "how sure" line
function accuracy(v, model) {
  const done = (v.accuracy ?? []).filter(a => a.model === model && a.rows >= 1000);
  return done.at(-1);
}

const LABEL = { above: "Undervalued", below: "Overvalued" };

// a player's value outlook from the latest Value_players.py run, as three plain figures with the checks and
// accuracy folded away under "How sure is this?"; v is /player's valuation block.
// heading/headingId/actions let the home page reuse it inside its popup
export default function ValueCard({ v, heading = "Value outlook", headingId = "vo-h", actions = null }) {
  if (!v) return null;
  const fc = accuracy(v, "forecast"), perf = accuracy(v, "performance");
  const priced = v.forecast_eur != null;
  return (
    <section className="mx-panel pl-card vo" aria-labelledby={headingId}>
      <div className="pl-card-h">
        <h2 id={headingId}>{heading}</h2>
        <span className="vo-tags">
          {LABEL[v.performance_label] && <span className={`vo-tag ${v.performance_label === "above" ? "up" : "down"}`}>{LABEL[v.performance_label]}</span>}
          {mixedSignal(v) && <span className="vo-tag">Mixed signal</span>}
          {v.rising_star && <span className="vo-tag up">Rising star</span>}
          {v.late_career && <span className="vo-tag">Late career</span>}
        </span>
      </div>
      <dl className="vo-qs">
        <div>
          <dt>Market price</dt>
          <dd>{v.price_eur != null
            ? <><b>{euros(v.price_eur)}</b><span>Transfermarkt, set {dayMonthYear(v.price_date)}
                {Date.parse(v.as_of) - Date.parse(v.price_date) > 180 * 86400000 && " · Over 180 days old at forecast"}</span></>
            : <span>No recent price was available for this forecast.</span>}</dd>
        </div>
        <div>
          <dt>Performance value</dt>
          <dd><b className={v.performance_label === "above" ? "up" : undefined}>{estimate(v.performance_eur)}</b>
            <span>What his current form, age and club strength point to{v.price_eur != null && ", compared with similarly priced players"}</span>
            <span>Likely range {estimate(v.performance_low_eur)} – {estimate(v.performance_high_eur)}. A rough guide, not a price.</span></dd>
        </div>
        {priced && (
          <div>
            <dt>Likely next price</dt>
            <dd><b>{estimate(v.forecast_eur)}</b><span>At Transfermarkt's next update ({change(v.forecast_eur, v.price_eur)}), likely {estimate(v.forecast_low_eur)} – {estimate(v.forecast_high_eur)}
              {mixedSignal(v) && ". This doesn't back up the label."}</span></dd>
          </div>
        )}
      </dl>
      <details className="vo-more">
        <summary>How sure is this?</summary>
        <p>Both ranges aim to cover 8 in 10 published valuations.{v.performance_label && ` He's labelled ${LABEL[v.performance_label].toLowerCase()} because his price sits ${v.performance_label === "above" ? "below" : "above"} his performance value's whole range.`}</p>
        <p>
          Based on {v.minutes?.toLocaleString("en-GB") ?? "—"} minutes this season, as of {dayMonthYear(v.as_of)}.
          {fc && <> Last season the next-update forecast was typically {fc.median_pct_miss}% off.</>}
          {perf && <> The performance value is rougher, typically {Math.round(perf.median_pct_miss)}% off.</>}
        </p>
      </details>
      {actions}
    </section>
  );
}
