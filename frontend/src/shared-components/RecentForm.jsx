import { dayMonthYear } from "../helpers/time.js";
import { matchUrl, onLink } from "../helpers/nav.js";

const RESULT = { W: "Won", D: "Drew", L: "Lost" };

export default function RecentForm({ row }) {
  const form = row.form ?? "";
  return (
    <span className="lg-form" role="group" aria-label="Recent matches, oldest first">
      {[...form].map((x, k) => {
        const game = row.form_matches?.[k];
        const badge = <b className={`${x}${k === form.length - 1 ? " last" : ""}`}>{x}</b>;
        if (!game) return <span key={k} title={RESULT[x]}>{badge}</span>;
        const { home, opponent, gf, ga, date } = game;
        const [host, guest, h, a] = home ? [row.team, opponent, gf, ga] : [opponent, row.team, ga, gf];
        const score = `${host} ${h}–${a} ${guest}`;
        return (
          <a key={date} href={matchUrl(host, guest, date)} onClick={onLink}
            aria-label={`${row.team} ${RESULT[x].toLowerCase()}, ${score}, ${date}`}>
            {badge}
            <span className="lg-form-tip" aria-hidden="true">
              <time dateTime={date}>{dayMonthYear(date)}</time>
              <strong>{score}</strong>
            </span>
          </a>
        );
      })}
    </span>
  );
}
