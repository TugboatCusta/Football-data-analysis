import { useState } from "react";
import { RotateCw } from "lucide-react";
import { dayKey, kickTime, longDay, tzLabel } from "../../helpers/time.js";
import Countdown from "./Countdown.jsx";
import SearchBox from "../../shared-components/SearchBox.jsx";

const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];

// headline and countdown follow the data: next gameweek, its first kick-off, the table leader.
// the search box stays the last child in every state so typing survives the data arriving.
export default function HomeBanner({ status, errorText, onRetry, nextGw, opener, complete, table, searchItems, searchRef }) {
  const [now] = useState(() => new Date());
  const search = <SearchBox items={searchItems} inputRef={searchRef} />;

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

  if (complete || !opener?.kickoff) {
    return <section className="banner">
      <div className="banner-copy">
        <h1>{complete ? "Season complete" : `Gameweek ${nextGw}`}</h1>
        <p>{complete ? "Explore the final standings and results." : "Kick-off times are still to be confirmed."}</p>
        {search}
      </div>
    </section>;
  }
  const { kickoff: ko, home_team: home, away_team: away } = opener;
  const kick = new Date(ko);
  const dayDiff = Math.round((new Date(dayKey(kick)) - new Date(dayKey(now))) / 864e5);
  const when = dayDiff === 0 ? "today" : dayDiff === 1 ? "tomorrow" : dayDiff < 7 ? longDay(ko).split(" ")[0] : longDay(ko);
  const head = now >= kick ? `Gameweek ${nextGw} is under way` : `Gameweek ${nextGw} starts ${when}`;

  // before the first results there is no table to talk about
  const [first, second] = table;
  const gap = first && second ? first.points - second.points : null;
  const lead = gap === null ? ""
    : gap === 0
      ? `${first.team} top the table on ${first.points} points, level with ${second.team}.`
      : `${first.team} top the table on ${first.points} points, ${WORDS[gap] ?? gap} clear of ${second.team}.`;

  return (
    <section className="banner">
      <div className="banner-copy">
        <h1>{head}</h1>
        <p>{home} v {away} opens it at {kickTime(ko)} {tzLabel}. {lead}</p>
        <Countdown kickoff={ko} home={home} away={away} />
        {search}
      </div>
    </section>
  );
}
