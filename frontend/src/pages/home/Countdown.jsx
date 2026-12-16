import { useEffect, useState } from "react";
import { kickTime, longDay, tzLabel } from "../../helpers/time.js";

const pad = n => String(n).padStart(2, "0");

// counts down to the first kick-off of the next gameweek
export default function Countdown({ kickoff, home, away }) {
  const [now, setNow] = useState(() => Date.now());
  const left = new Date(kickoff) - now;
  const started = left <= 0;

  useEffect(() => {
    if (started) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [started]);

  const label = `${home} v ${away} kicks off ${longDay(kickoff)} at ${kickTime(kickoff)} ${tzLabel}`;
  if (started) {
    return <div className="countdown live"><span className="cd-label">{home} v {away} has kicked off</span></div>;
  }

  const t = Math.floor(left / 1000);
  const units = [[Math.floor(t / 86400), Math.floor(t / 86400) === 1 ? "day" : "days"], [pad(Math.floor(t % 86400 / 3600)), "hrs"], [pad(Math.floor(t % 3600 / 60)), "mins"], [pad(t % 60), "secs"]];
  return (
    <div className="countdown" role="timer" aria-label={label}>
      <span className="cd-label" aria-hidden="true">Kick-off in</span>
      {units.map(([v, u]) => <span className="cd-unit" key={u} aria-hidden="true"><b>{v}</b>{u}</span>)}
    </div>
  );
}
