import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp } from "lucide-react";
import { estimate, getJson } from "../../helpers/api.js";
import { dayMonthYear } from "../../helpers/time.js";
import { onLink, teamUrl } from "../../helpers/nav.js";
import { useSlideTo } from "../../helpers/useSlideTo.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";
import Footer from "../../shared-components/Footer.jsx";
import "./track.css";

const pct = v => (v == null ? "—" : `${Math.round(v)}%`);
const seasonLabel = s => (s.kind === "live" ? "Live calls" : s.season + (s.matches < 380 ? " so far" : ""));

// one plain sentence on where the Genie stands, from log loss (the fairer score of the two)
function verdict(s) {
  const g = s.genie.log_loss, b = s.bookmaker?.log_loss;
  const base = g < s.base_rates ? "clearly better than guessing from past results" : "no better than guessing from past results";
  if (b == null) return `${base[0].toUpperCase()}${base.slice(1)}.`;
  const book = g <= b ? "Level with or ahead of the bookmaker" : g - b < 0.015 ? "Just behind the bookmaker" : "Behind the bookmaker";
  return `${book}, ${base}.`;
}

function SeasonToggle({ seasons, value, onPick }) {
  const [box, on] = useSlideTo(value);
  return (
    <div className="pl-toggle tr-seasons" role="group" aria-label="Season" ref={box}>
      {seasons.map((s, i) => <button key={s.kind + s.season} type="button" aria-pressed={i === value} onClick={() => onPick(i)}>{seasonLabel(s)}</button>)}
      <div className="pl-toggle-on" ref={on} aria-hidden="true">{seasons.map(s => <span key={s.kind + s.season}>{seasonLabel(s)}</span>)}</div>
    </div>
  );
}

// a 0-100% track with the share filled in
function Bar({ label, value, me, down }) {
  return (
    <div className={`tr-bar${me ? " me" : ""}${down ? " down" : ""}`}>
      <span className="tr-bar-k">{label}</span>
      <span className="tr-track" aria-hidden="true"><i style={{ "--w": (value ?? 0) / 100 }} /></span>
      <b>{pct(value)}</b>
    </div>
  );
}

function Matches({ m }) {
  const [pick, setPick] = useState(0);
  const s = m.seasons[pick];
  return (
    <section className="mx-panel tr-card tr-matches" aria-labelledby="tr-m">
      <div className="tr-card-h">
        <h2 id="tr-m">Match predictor</h2>
        <p>Home win, draw and away win chances, checked against what happened.</p>
      </div>
      <SeasonToggle seasons={m.seasons} value={pick} onPick={setPick} />

      <div className="tr-split">
        <div>
          <h3>Right pick <span>how often its most likely result happened</span></h3>
          <Bar label="Genie" value={s.genie.right_pct} me />
          <Bar label="Bookmaker" value={s.bookmaker?.right_pct} />
          <Bar label="Always home win" value={s.always_home_pct} />
        </div>
        <div>
          <h3>Log loss <span>lower is better; punishes confident wrong calls</span></h3>
          <dl className="tr-ll">
            <div className="me"><dt>Genie</dt><dd>{s.genie.log_loss.toFixed(3)}</dd></div>
            <div><dt>Bookmaker</dt><dd>{s.bookmaker ? s.bookmaker.log_loss.toFixed(3) : "—"}</dd></div>
            <div><dt>Past results only</dt><dd>{s.base_rates.toFixed(3)}</dd></div>
          </dl>
          <p className="tr-verdict">{verdict(s)}</p>
          <p className="tr-note">
            {s.matches} matches.{" "}
            {s.unseen ? "The Genie never saw these games before predicting them."
              : `The Genie’s settings were chosen with ${m.unseen_from.slice(0, 4) - 1}-${m.unseen_from.slice(2, 4)} results in view, so this season is a softer test.`}
          </p>
        </div>
      </div>

      <div className="tr-block">
        <h3>When the Genie says… <span>seasons from {m.unseen_from} only</span></h3>
        <ol className="tr-cal">
          {m.calibration.map(c => (
            <li key={c.from_pct}>
              <span className="tr-cal-k">{c.from_pct}–{c.to_pct}%</span>
              <span className="tr-track" aria-hidden="true">
                <i style={{ "--w": c.happened_pct / 100 }} />
                <em style={{ "--x": c.said_pct / 100 }} />
              </span>
              <span className="tr-cal-v">it happened <b>{pct(c.happened_pct)}</b><span className="tr-sr">; the Genie said {pct(c.said_pct)} on average</span></span>
            </li>
          ))}
        </ol>
        <p className="tr-note">The bar is how often it happened; the white mark is what the Genie said on average. Close together means its chances can be taken at face value.</p>
      </div>

      <div className="tr-block">
        <h3>Latest live calls</h3>
        {m.latest.length ? (
          <ol className="tr-live">
            {m.latest.map(c => (
              <li key={c.date + c.home_team}>
                <span className="tr-live-m">{c.home_team} v {c.away_team}<small>{dayMonthYear(c.date)}</small></span>
                <span className="tr-live-p">Home {c.chances[0]}% · Draw {c.chances[1]}% · Away {c.chances[2]}%</span>
                <span className={`tr-live-r${c.pick === c.result ? " hit" : ""}`}>{c.pick === c.result ? "Most likely happened" : "Didn’t happen"}</span>
              </li>
            ))}
          </ol>
        ) : <p className="tr-empty">None graded yet. Every prediction published before kickoff is graded here once the match is played.</p>}
      </div>
    </section>
  );
}

function Values({ v }) {
  return (
    <section className="mx-panel tr-card" aria-labelledby="tr-v">
      <div className="tr-card-h">
        <h2 id="tr-v">Player values</h2>
        <p>The Genie’s forecast of each player’s next Transfermarkt price, against assuming the price stays the same.</p>
      </div>
      <table className="tr-table">
        <thead><tr><th scope="col">Season</th><th scope="col">Genie’s typical miss</th><th scope="col">Price stays the same</th><th scope="col">Range held</th></tr></thead>
        <tbody>
          {v.seasons.map(s => (
            <tr key={s.season}>
              <th scope="row">{s.season}{!s.complete && <small>so far</small>}</th>
              <td><b>{pct(s.genie.median_pct_miss)}</b><small>{estimate(s.genie.avg_miss_eur)} avg</small></td>
              <td>{s.no_change ? <><b>{pct(s.no_change.median_pct_miss)}</b><small>{estimate(s.no_change.avg_miss_eur)} avg</small></> : "—"}</td>
              <td><b>{pct(s.genie.range_holds_pct)}</b></td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="tr-note tr-pad">Typical miss is the median gap to the next price. Range held is how often the next price landed inside the Genie’s likely range; it aims for 80%. {v.seasons.reduce((n, s) => n + s.checks, 0).toLocaleString("en-GB")} checks in all.</p>
    </section>
  );
}

function Labels({ v }) {
  // opens on the latest full season; the season in progress is one click away
  const [pick, setPick] = useState(Math.max(0, v.labels.findIndex(l => l.complete)));
  const l = v.labels[pick];
  const seasons = v.labels.map(x => ({ kind: "backtest", season: x.season, matches: x.complete ? 380 : 0 }));
  return (
    <section className="mx-panel tr-card" aria-labelledby="tr-l">
      <div className="tr-card-h">
        <h2 id="tr-l">Undervalued and Overvalued calls</h2>
        <p>What happened to a player’s price at the next update after the Genie labelled him.</p>
      </div>
      <SeasonToggle seasons={seasons} value={pick} onPick={setPick} />
      <div className="tr-labels">
        <Bar label={`Undervalued (${l.undervalued}): price rose`} value={l.under_rose_pct} me />
        <Bar label="All players: price rose" value={l.all_rose_pct} />
        <Bar label={`Overvalued (${l.overvalued}): price fell`} value={l.over_fell_pct} me down />
        <Bar label="All players: price fell" value={l.all_fell_pct} />
      </div>
      <p className="tr-note tr-pad">
        {v.labels_on ? "Labels are on: every full season passed the balance check (neither label used far more than the other, ranges held at least 75%)."
          : "Labels are off: a full season failed the balance check, so the site shows the gap without a label."}
      </p>
    </section>
  );
}

// how far a club finished from where the Genie put it before the season
function Moved({ by }) {
  if (by === 0) return <span className="tr-moved same">Spot on</span>;
  const up = by > 0;
  return (
    <span className={`tr-moved ${up ? "up" : "down"}`}>
      {up ? <ArrowUp size={14} aria-hidden="true" /> : <ArrowDown size={14} aria-hidden="true" />}
      {Math.abs(by)}<span className="tr-sr">{up ? " places higher than predicted" : " places lower than predicted"}</span>
    </span>
  );
}

// the table the Genie predicted before each season's first game, against the final (or current) table
function Tables({ tables }) {
  const [pick, setPick] = useState(Math.max(0, tables.findIndex(t => t.complete)));
  const t = tables[pick];
  const now = t.complete ? "Final" : "Now";
  const rows = [...t.teams].sort((a, b) => (a.position ?? 99) - (b.position ?? 99) || a.predicted_position - b.predicted_position);
  const seasons = tables.map(x => ({ kind: "backtest", season: x.season, matches: x.complete ? 380 : 0 }));
  const ord = n => { const s = ["th", "st", "nd", "rd"], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
  const graded = rows.filter(r => r.position != null).map(r => ({ ...r, by: r.predicted_position - r.position }));
  const risers = [...graded].sort((a, b) => b.by - a.by).filter(r => r.by > 0).slice(0, 3);
  const fallers = [...graded].sort((a, b) => a.by - b.by).filter(r => r.by < 0).slice(0, 3);
  const close = [...graded].sort((a, b) => Math.abs(a.by) - Math.abs(b.by) || a.position - b.position).filter(r => Math.abs(r.by) <= 1).slice(0, 3);
  const finished = t.complete ? "finished" : "sit now";
  const club = r => <><span className="tr-crest" aria-hidden="true"><ClubBadge team={r.team} /></span>{r.team}</>;
  // three short lists answer "did it call it?"; the full table waits behind a click
  const list = (title, note, clubs, tone) => (
    <div className={tone}>
      <h3>{title} <span>{note}</span></h3>
      {clubs.length ? <ul>{clubs.map(r => (
        <li key={r.team}><a href={teamUrl(r.team)} onClick={onLink}>{club(r)}</a><small>predicted {ord(r.predicted_position)}, {finished} {ord(r.position)}</small></li>
      ))}</ul> : <p className="tr-call-none">None this time.</p>}
    </div>
  );
  return (
    <section className="mx-panel tr-card tr-tables" aria-labelledby="tr-t">
      <div className="tr-card-h">
        <h2 id="tr-t">Did the Genie call the table?</h2>
        <p>Before {t.season} kicked off, it predicted where every club would finish.</p>
      </div>
      <SeasonToggle seasons={seasons} value={pick} onPick={setPick} />
      <p className="tr-call-lead">It put <b>{t.within_two} of 20 clubs</b> within two places of where they {finished}, and got <b>{t.top_six_right} of the top six</b> right.</p>
      <div className="tr-call-cols">
        {list("Called it", "within one place", close)}
        {list("Better than expected", "biggest climbs", risers, "up")}
        {list("Worse than expected", "biggest drops", fallers, "down")}
      </div>
      <details className="tr-call-all">
        <summary>See all 20 clubs</summary>
        <table className="tr-table tr-std">
          <thead><tr>
            <th scope="col">{now}</th><th scope="col">Club</th><th scope="col">Predicted</th><th scope="col">Difference</th>
          </tr></thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.team}>
                <td><b>{r.position ?? "—"}</b></td>
                <th scope="row"><a href={teamUrl(r.team)} onClick={onLink}>{club(r)}</a></th>
                <td><b>{r.predicted_position}</b></td>
                <td>{r.position != null ? <Moved by={r.by ?? r.predicted_position - r.position} /> : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}


// how often FotGenie's models got it right, on games and prices they hadn't seen; /track-record
export default function TrackRecordPage() {
  const [data, setData] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    document.title = "Track record · FotGenie";
    const controller = new AbortController();
    getJson("/track-record", controller.signal).then(setData).catch(() => {
      if (!controller.signal.aborted) setData(false);
    });
    return () => { controller.abort(); document.title = "FotGenie · Premier League"; };
  }, [attempt]);

  return <>
    <main id="main" className="tr-page" aria-busy={data === null}>
      <div className="tr-bar-h">
        <h1>Track record</h1>
        <p>How often the Genie gets it right, checked on games and prices it hadn’t seen.{data?.values && ` Updated ${dayMonthYear(data.values.as_of)}.`}</p>
      </div>
      {data === null && <p className="tr-empty" role="status">Loading the track record…</p>}
      {data === false && <p className="tr-empty" role="alert">
        Couldn’t load the track record. <button className="retry" onClick={() => { setData(null); setAttempt(a => a + 1); }}>Try again</button>
      </p>}
      {data && <div className="tr-grid">
        {data.matches ? <ErrorBoundary panel label="match track record"><Matches m={data.matches} /></ErrorBoundary>
          : <p className="tr-empty">The match predictor hasn’t been checked yet.</p>}
        {data.tables && <ErrorBoundary panel label="predicted tables"><Tables tables={data.tables} /></ErrorBoundary>}
        {data.values ? <>
          <ErrorBoundary panel label="value track record"><Values v={data.values} /></ErrorBoundary>
          <ErrorBoundary panel label="label track record"><Labels v={data.values} /></ErrorBoundary>
        </> : <p className="tr-empty">The value model hasn’t been checked yet.</p>}
        <details className="mx-panel tr-more">
          <summary>How we test</summary>
          <div>
            <p>Every number here comes from predictions made without the answer. For each season, the Genie learns only from earlier seasons, then predicts that season’s matches and prices. Nothing is retuned after seeing the result.</p>
            <p>Bookmaker odds are a yardstick only. They are never fed into the Genie, and nothing on this page is betting advice.</p>
            <p>Player prices are Transfermarkt’s. A forecast is checked against the first price Transfermarkt publishes within 200 days.</p>
          </div>
        </details>
      </div>}
    </main>
    <Footer />
  </>;
}
