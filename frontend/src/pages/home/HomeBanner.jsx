import { RotateCw } from "lucide-react";
import MatchdayStatus from "./MatchdayStatus.jsx";

// the top of the home page. Once fixtures load, MatchdayStatus writes the headline and countdown.
export default function HomeBanner({ status, errorText, onRetry, nextGw, gameweeks, dated, complete, table, search }) {
  if (status === "loading") {
    return (
      <section className="banner">
        <div className="banner-copy">
          <h1 className="visually-hidden">Loading the latest Premier League data</h1>
          <div className="sk sk-title" aria-hidden="true" />
          <div className="sk sk-text" aria-hidden="true" />
          <div className="sk sk-count" aria-hidden="true" />
          {search}
        </div>
      </section>
    );
  }

  if (status === "error") {
    return (
      <section className="banner">
        <div className="banner-copy">
          <h1>Latest data unavailable</h1>
          <p role="alert">{errorText}</p>
          <div className="retry-row">
            <button className="retry" onClick={onRetry}><RotateCw size={16} aria-hidden="true" />Try again</button>
          </div>
          {search}
        </div>
      </section>
    );
  }

  if (complete || !dated) {
    return <section className="banner">
      <div className="banner-copy">
        <h1>{complete ? "Season complete" : `Gameweek ${nextGw}`}</h1>
        <p>{complete ? "Explore the final standings and results." : "Kick-off times are still to be confirmed."}</p>
        {search}
      </div>
    </section>;
  }
  return (
    <section className="banner">
      <div className="banner-copy">
        <MatchdayStatus gameweeks={gameweeks} table={table} />
        {search}
      </div>
    </section>
  );
}
