import { useEffect, useState } from "react";
import { RotateCw } from "lucide-react";
import { estimate, euros, getJson } from "../../helpers/api.js";
import { onLink, playerUrl } from "../../helpers/nav.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";

const GROUPS = [["GKP", "Goalkeepers"], ["DEF", "Defenders"], ["MID", "Midfielders"], ["FWD", "Forwards"]];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const monthYear = d => `${MONTHS[Number(d.slice(5, 7)) - 1]} ${d.slice(0, 4)}`;
const xg = v => (v == null ? "—" : v.toFixed(1));

// one club's players this season, grouped by position, most minutes first
// showForecast adds the predicted next Transfermarkt value (Value_players.py)
export function SquadTable({ squad, showForecast = false }) {
  const newest = squad.players.reduce((d, p) => (p.value_date && p.value_date > d ? p.value_date : d), "");
  return (
    <>
      {GROUPS.map(([pos, title]) => {
        const ps = squad.players.filter(p => p.position === pos);
        if (!ps.length) return null;
        return (
          <table className="sq" key={pos}>
            <caption>{title}</caption>
            <thead>
              <tr>
                <th scope="col">Player</th>
                <th scope="col" title="Starts">St</th>
                <th scope="col" className="sq-wide" title="Minutes">Min</th>
                <th scope="col" title="Goals">G</th>
                <th scope="col" title="Assists">A</th>
                <th scope="col" className="sq-wide" title="Expected goals">xG</th>
                <th scope="col" className="sq-wide" title="Fantasy Premier League points">FPL</th>
                <th scope="col" title="Transfermarkt market value">Value</th>
                {showForecast && <th scope="col" className="sq-wide" title="Forecast of his next Transfermarkt value">Next</th>}
              </tr>
            </thead>
            <tbody>
              {ps.map(p => (
                <tr key={p.name} className={p.minutes ? "" : "idle"}>
                  <th scope="row">
                    {/* full name, or the shorter FPL name on narrow screens */}
                    <a className="sq-name" href={playerUrl(p.id)} onClick={onLink}><span className="sq-full">{p.name}</span><span className="sq-short" aria-hidden="true">{p.short_name}</span></a>
                    <span className="sq-meta">{[p.nationality, p.age != null && `${p.age}`].filter(Boolean).join(" · ")}</span>
                  </th>
                  <td>{p.starts ?? "—"}</td>
                  <td className="sq-wide">{p.minutes ?? "—"}</td>
                  <td>{p.goals ?? "—"}</td>
                  <td>{p.assists ?? "—"}</td>
                  <td className="sq-wide">{xg(p.xg)}</td>
                  <td className="sq-wide">{p.fpl_points ?? "—"}</td>
                  <td className="sq-val">{p.value_eur != null ? euros(p.value_eur) : <span title="No Transfermarkt value on record">—</span>}</td>
                  {showForecast && <td className="sq-wide sq-val">{p.forecast_eur != null ? estimate(p.forecast_eur) : <span title="No forecast: too few minutes or no recent price">—</span>}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        );
      })}
      <p className="mx-muted sq-note">
        {squad.season} totals cover all clubs. Sportmonks supplies starts, minutes, goals and assists.
        Fantasy Premier League supplies xG and points. Values are the latest on Transfermarkt{newest && `, up to ${monthYear(newest)}`}.
        A dash means data is unavailable. Faded rows have no recorded minutes.
      </p>
    </>
  );
}

// the Players tab: switch between the two clubs; both squads load the first time the tab opens
export default function Squads({ home, away }) {
  const [team, setTeam] = useState(home);
  const [state, setState] = useState({ status: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    Promise.all([home, away].map(t => getJson(`/squad?team=${encodeURIComponent(t)}`, abort.signal)))
      .then(([h, a]) => setState({ status: "ready", squads: { [home]: h, [away]: a } }))
      .catch(() => { if (!abort.signal.aborted) setState({ status: "error" }); });
    return () => abort.abort();
  }, [home, away, attempt]);

  return (
    <div className="sq-wrap">
      <div className="sq-pick" role="group" aria-label="Show players for">
        {[home, away].map(t => (
          <button key={t} aria-pressed={team === t} onClick={() => setTeam(t)}><ClubBadge team={t} />{t}</button>
        ))}
      </div>
      {state.status === "loading" && <p className="mx-muted" aria-live="polite">Loading players…</p>}
      {state.status === "error" && (
        <div className="mx-wait">
          <p className="mx-muted">Couldn't load the players. Please try again in a moment.</p>
          <button className="retry" onClick={() => { setState({ status: "loading" }); setAttempt(a => a + 1); }}><RotateCw size={16} aria-hidden="true" />Try again</button>
        </div>
      )}
      {state.status === "ready" && <div className="rp-change" key={team}><SquadTable squad={state.squads[team]} /></div>}
    </div>
  );
}
