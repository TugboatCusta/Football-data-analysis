import { useState } from "react";
import { ChevronLeft, ChevronRight, ArrowDown, ArrowUp } from "lucide-react";
import { allClubs } from "../../data/clubs.js";
import { onLink, playerUrl } from "../../helpers/nav.js";
import { readableInk } from "../../helpers/clubColours.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

// 13 -> "13", 0.874 with 2 decimals -> "0.87", 1340 minutes -> "1,340", percentages get their sign
const show = (card, v) => (v == null ? "—"
  : `${card.decimals ? v.toFixed(card.decimals) : Math.round(v).toLocaleString("en-GB")}${card.unit}`);
const initials = name => name.split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase();

// a player's picture slot: their photo once one is added (public/players/<id>.webp), else initials on club colours
function Face({ id, name, club }) {
  const [missing, setMissing] = useState(false);
  const [, bg, fg] = allClubs[club] ?? [null, "#262a30", "#f2f3f5"];
  return (
    <span className="lg-face" style={missing ? { background: bg, color: readableInk(bg, fg) } : undefined} aria-hidden="true">
      {missing ? initials(name) : <img src={`/players/${id}.webp`} alt="" width="36" height="36" loading="lazy" onError={() => setMissing(true)} />}
    </span>
  );
}

function Who({ kind, r }) {
  if (kind === "teams") {
    return <span className="lg-who"><ClubBadge team={r.team} /><span className="nm">{r.team}</span></span>;
  }
  return (
    <span className="lg-who">
      <Face id={r.id} name={r.name} club={r.club} />
      <span className="lg-who-t">
        <a className="nm" href={playerUrl(r.id)} onClick={onLink}>{r.name}</a>
        <small><ClubBadge team={r.club} />{r.club}</small>
      </span>
    </span>
  );
}

// the leader's value sits in a pill in their club's colours
function Value({ card, r, lead }) {
  const club = allClubs[r.club ?? r.team];
  const style = lead && club ? { background: club[1], color: readableInk(club[1], club[2]) } : undefined;
  return <span className={`lg-val${lead ? " lead" : ""}`} style={style}>{show(card, r.value)}</span>;
}

// every stat's top three, grouped into sections; each card's title opens its full list
export function StatCards({ kind, data, listUrl }) {
  const cards = data.cards ?? [];
  return (
    <>
      {data.sections.map(sec => {
        const mine = cards.filter(c => c.section === sec);
        if (!mine.length) return null;
        return (
          <section key={sec} className="lg-sec" aria-labelledby={`sec-${sec}`}>
            <h2 id={`sec-${sec}`}>{sec}</h2>
            <div className="lg-grid">
              {mine.map(c => (
                <article key={c.key} className="mx-panel lg-stat">
                  <a className="lg-stat-h" href={listUrl(c.key)} onClick={onLink}>
                    <h3>{c.label}</h3>
                    <ChevronRight size={18} strokeWidth={2.2} aria-hidden="true" />
                    <span className="visually-hidden">, full list of {c.count}</span>
                  </a>
                  <ol>
                    {c.rows.map((r, i) => (
                      <li key={r.id ?? r.team}>
                        {kind === "teams" && <span className="lg-rank">{r.rank}</span>}
                        <Who kind={kind} r={r} />
                        <Value card={c} r={r} lead={i === 0} />
                      </li>
                    ))}
                  </ol>
                </article>
              ))}
            </div>
          </section>
        );
      })}
      {kind === "players" && (
        <p className="mx-muted lg-note lg-rule">
          Per 90, percentage and rating lists only include players with 900 minutes, or 30% of their club's minutes in the season still being played.
        </p>
      )}
    </>
  );
}

// one stat, everyone ranked; the value column can be flipped to see the other end
export function StatList({ kind, card, backUrl }) {
  const [flip, setFlip] = useState(false);
  const rows = flip ? [...card.rows].reverse() : card.rows;
  const best = card.lower_is_better ? "lowest" : "highest";
  return (
    <section className="mx-panel lg-card">
      <div className="lg-card-h">
        <a className="mx-back lg-back" href={backUrl} onClick={onLink}><ChevronLeft size={16} strokeWidth={2.2} aria-hidden="true" />All stats</a>
        <h2>{card.label}</h2>
      </div>
      <table className="lg-list">
        <caption className="visually-hidden">{card.label}, {card.count} {kind === "teams" ? "teams" : "players"}</caption>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">{kind === "teams" ? "Team" : "Player"}</th>
            {kind === "players" && <th scope="col" className="lg-mins">Mins</th>}
            <th scope="col" aria-sort={flip !== card.lower_is_better ? "ascending" : "descending"}>
              <button className="lg-sort" onClick={() => setFlip(f => !f)}>
                {card.label.length > 18 ? "Value" : card.label}
                {flip ? <ArrowUp size={14} aria-hidden="true" /> : <ArrowDown size={14} aria-hidden="true" />}
                <span className="visually-hidden">, {flip ? `showing the other end; switch back to ${best} first` : `${best} first; switch to the other end`}</span>
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(r => (
            <tr key={r.id ?? r.team}>
              <td className="lg-pos">{r.rank}</td>
              <th scope="row"><Who kind={kind} r={r} /></th>
              {kind === "players" && <td className="lg-mins">{r.minutes?.toLocaleString("en-GB") ?? "—"}</td>}
              <td><Value card={card} r={r} lead={r.rank === 1} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
