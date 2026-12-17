import { estimate, euros, roundEstimate } from "../../helpers/api.js";
import { dayMonthYear } from "../../helpers/time.js";
import "./value.css";

// "+9%" / "−7%" against his current price
// worked out from the rounded estimate, so the figure and its change always agree
const change = (value, price) => {
  const pct = Math.round(100 * (roundEstimate(value) / price - 1));
  return pct === 0 ? "level with" : `${pct > 0 ? "+" : "−"}${Math.abs(pct)}%`;
};

// his value from this season's football against his price, in words: "2.2× his price", "49% below his price"
function relative(v) {
  if (!v.price_eur) return null;
  const g = roundEstimate(v.performance_eur) / v.price_eur;
  if (g >= 1.5) return `${g.toFixed(1)}× his price`;
  if (g > 1) return `${Math.round((g - 1) * 100)}% above his price`;
  if (g < 1) return `${Math.round((1 - g) * 100)}% below his price`;
  return "level with his price";
}

// the latest season the forecast was checked on, for the "how sure" line
function accuracy(v, model) {
  const done = (v.accuracy ?? []).filter(a => a.model === model && a.rows >= 1000);
  return done.at(-1);
}

const LABEL = { above: "Undervalued", below: "Overvalued" };

// a player's value outlook from the latest Value_players.py run, as three plain questions with the ranges and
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
          {v.rising_star && <span className="vo-tag up">Rising star</span>}
          {v.late_career && <span className="vo-tag">Late career</span>}
        </span>
      </div>
      <dl className="vo-qs">
        <div>
          <dt>What is he valued at?</dt>
          <dd>{v.price_eur != null
            ? <><b>{euros(v.price_eur)}</b><span>Transfermarkt, set {dayMonthYear(v.price_date)}</span></>
            : <span>Transfermarkt hasn't priced him in the last year.</span>}</dd>
        </div>
        <div>
          <dt>What is his football worth?</dt>
          <dd><b className={v.performance_label === "above" ? "up" : undefined}>{estimate(v.performance_eur)}</b>
            <span>The Genie's value from this season's football{v.price_eur != null && <>: {relative(v)}</>}</span></dd>
        </div>
        {priced && (
          <div>
            <dt>Where is his price heading?</dt>
            <dd><b>{estimate(v.forecast_eur)}</b><span>Likely at Transfermarkt's next update ({change(v.forecast_eur, v.price_eur)})</span></dd>
          </div>
        )}
      </dl>
      <details className="vo-more">
        <summary>How sure is this?</summary>
        <p>8 times in 10 the real figure lands in these ranges:</p>
        <ul>
          <li>The Genie's value: {estimate(v.performance_low_eur)} – {estimate(v.performance_high_eur)}</li>
          {priced && <li>Next update: {estimate(v.forecast_low_eur)} – {estimate(v.forecast_high_eur)}</li>}
        </ul>
        <p>
          Based on {v.minutes?.toLocaleString("en-GB") ?? "—"} minutes this season, as of {dayMonthYear(v.as_of)}.
          {fc && <> Last season the next-update forecast was typically {fc.median_pct_miss}% off.</>}
          {perf && <> The Genie's value is rougher, typically {Math.round(perf.median_pct_miss)}% off.</>}
        </p>
      </details>
      {actions}
    </section>
  );
}
