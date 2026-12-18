import { kickTime, longDay, tzLabel } from "../../helpers/time.js";

const pad = n => String(n).padStart(2, "0");

// counts down to the next kick-off
export default function Countdown({ kickoff, match, verb, left }) {
  const label = `${match} ${verb} ${longDay(kickoff)} at ${kickTime(kickoff)} ${tzLabel}`;
  const t = Math.ceil(left / 1000);
  const units = [[Math.floor(t / 86400), Math.floor(t / 86400) === 1 ? "day" : "days"], [pad(Math.floor(t % 86400 / 3600)), "hrs"], [pad(Math.floor(t % 3600 / 60)), "mins"], [pad(t % 60), "secs"]];
  return (
    <div className="countdown" role="timer" aria-label={label}>
      <span className="cd-label" aria-hidden="true">Kick-off in</span>
      {units.map(([v, u]) => <span className="cd-unit" key={u} aria-hidden="true"><b>{v}</b>{u}</span>)}
    </div>
  );
}
