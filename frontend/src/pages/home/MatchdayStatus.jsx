import { useState } from "react";
import { dayKey, kickTime, longDay, tzLabel } from "../../helpers/time.js";
import { matchday, useNow } from "../../helpers/matchday.js";
import Countdown from "./Countdown.jsx";

const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
const count = n => `${n} ${n === 1 ? "match" : "matches"}`;
const name = m => `${m.home_team} v ${m.away_team}`;

// "A v B", "A v B and C v D", or "A v B and 3 more"
const names = list => list.length < 3 ? list.map(name).join(" and ") : `${name(list[0])} and ${list.length - 1} more`;

function dayWord(kickoff, now) {
  const days = Math.round((new Date(dayKey(kickoff)) - new Date(dayKey(now))) / 864e5);
  return days === 0 ? "today" : days === 1 ? "tomorrow" : days < 7 ? longDay(kickoff).split(" ")[0] : longDay(kickoff);
}

// before the first results there is no table to talk about
function leader([first, second]) {
  if (!first || !second) return "";
  const gap = first.points - second.points;
  return gap === 0
    ? `${first.team} top the table on ${first.points} points, level with ${second.team}.`
    : `${first.team} top the table on ${first.points} points, ${WORDS[gap] ?? gap} clear of ${second.team}.`;
}

// the banner's headline, sentence and countdown. It moves by itself from counting down, to live, to the next kick-off.
export default function MatchdayStatus({ gameweeks, table }) {
  const [live, setLive] = useState(false);
  const now = useNow(!live);
  const day = matchday(gameweeks, now);
  const { mode, gw, next, waiting, continues } = day;
  const playing = day.live.length > 0;
  if (playing !== live) setLive(playing);

  // a new stage slides in; the first one arrives with the banner's own entrance
  const stage = `${mode}-${gw}-${playing}-${next[0]?.start}`;
  const [first] = useState(stage);
  const swap = stage === first ? "" : " stage-in";

  const at = next.length ? `${kickTime(next[0].kickoff)} ${tzLabel}` : "";
  const kicksOff = next.length === 1 ? "kicks off" : "kick off";
  // with results missing the table may be out of date, so say that instead of who leads it
  const extra = waiting.length
    ? <span className="cd-wait"><i aria-hidden="true" />Awaiting results from {count(waiting.length)}</span>
    : mode === "next" ? leader(table) : "";

  const head = mode === "live" ? `Gameweek ${gw} is live`
    : mode === "next" ? `Gameweek ${gw} ${continues ? "continues" : "starts"} ${dayWord(next[0].kickoff, now)}`
    : `Gameweek ${gw}`;
  const text = playing ? `${names(day.live)} ${day.live.length === 1 ? "is" : "are"} under way.${next.length && next[0].gw === gw ? ` Next kick-off: ${dayWord(next[0].kickoff, now)} at ${at}.` : ""}`
    : mode === "live" ? `Next up: ${names(next)} at ${at}.`
    : mode === "next" ? `${names(next)} ${kicksOff} at ${at}.`
    : "Every match with a confirmed date has been played.";

  return (
    <div className={`stage${swap}`} key={stage}>
      <h1>{head}</h1>
      <p>{text} {extra}</p>
      {playing || mode === "waiting"
        ? <div className="countdown" role="status">
            <span className={`cd-state${playing ? " on" : ""}`}><i aria-hidden="true" />{playing ? `Live now · ${count(day.live.length)}` : "Awaiting results"}</span>
          </div>
        : <Countdown kickoff={next[0].kickoff} match={names(next)} verb={kicksOff} left={next[0].start - now} />}
    </div>
  );
}
