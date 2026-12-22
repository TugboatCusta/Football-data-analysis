import { useState } from "react";
import { ArrowRight, ArrowRightLeft, Trophy, MonitorPlay, CircleDot, Goal, UserRound } from "lucide-react";
import { playerUrl, onLink } from "../../helpers/nav.js";
import { pairColours } from "../../helpers/clubColours.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import PlayedDifferently from "./PlayedDifferently.jsx";
import Heatmap from "./Heatmap.jsx";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";
import PlayerPhoto from "../../shared-components/PlayerPhoto.jsx";
import { StatsCompare, Meetings, FormStrip } from "./MatchParts.jsx";
import "./report.css";

const scoring = ["goal","penalty","owngoal"];
const cards = ["yellowcard","redcard","yellowredcard"];
const labels = {goal:"Goal",penalty:"Penalty",owngoal:"Own goal",missed_penalty:"Missed penalty",substitution:"Substitution",yellowcard:"Yellow card",redcard:"Red card",yellowredcard:"Second yellow",VAR:"VAR",VAR_CARD:"VAR review",corner:"Corner"};
const minute = e => e.minute == null ? "—" : e.minute + (e.extra ? "+" + e.extra : "") + "′";
const rank = (a,b) => (b.rating ?? -1) - (a.rating ?? -1);
const key = p => p.sportmonks_player_id ?? p.name;

function Name({id,children}) {
  return id ? <a href={playerUrl(id)} onClick={onLink}>{children}</a> : <span>{children}</span>;
}

export function Scorers({m,side}) {
  const goals = m.events.filter(e => e.side === side && scoring.includes(e.kind));
  return <div className="rp-scorers">{goals.map((e,i) =>
    <div key={i}><Name id={e.player_id}>{e.name || "Goal"}</Name> <b>{minute(e)}</b>{e.kind === "penalty" ? " (P)" : e.kind === "owngoal" ? " (OG)" : ""}</div>
  )}</div>;
}

export function Options({items,value,change,label}) {
  return <div className="rp-options" role="group" aria-label={label}>{items.map(x =>
    <button key={x} aria-pressed={value===x} onClick={()=>change(x)}>{x}</button>)}</div>;
}

function Rating({n}) {
  if (n == null) return <span className="mx-muted">—</span>;
  const band = n>=9 ? "elite" : n>=8 ? "high" : n>=7 ? "good" : n>=6 ? "fair" : "low";
  return <b className={"rp-rating "+band}>{n.toFixed(2)}</b>;
}

function Timeline({m,summary=false}) {
  const [filter,setFilter]=useState("All");
  const groups={All:null,Goals:[...scoring,"missed_penalty"],Cards:cards,Substitutions:["substitution"],VAR:["VAR","VAR_CARD"]};
  const events=m.events.filter(e=>summary ? [...scoring,"redcard","yellowredcard"].includes(e.kind) : !groups[filter] || groups[filter].includes(e.kind));
  return <>
    {!summary && <Options items={Object.keys(groups)} value={filter} change={setFilter} label="Events" />}
    <div key={filter} className="rp-change">
    {!events.length && <p className="mx-muted">{m.events.length ? "No matching events." : "Event data unavailable."}</p>}
    <ol className="rp-events">{events.map((e,i)=>{
      const goal=scoring.includes(e.kind), sub=e.kind==="substitution";
      const Icon=goal ? Goal : sub ? ArrowRightLeft : e.kind.startsWith("VAR") ? MonitorPlay : CircleDot;
      const detail=sub && e.related ? "Off " : e.kind==="goal" && e.related ? "Assist " : null;
      return <li key={i} className={e.side || "unknown"}>
        <time>{minute(e)}</time>
        <div className="rp-incident">
          {cards.includes(e.kind) ? <i className={e.kind}/> : <Icon size={16} className={goal?"rp-green":""}/>}
          <div>
            <strong><Name id={e.player_id}>{e.name || e.team}</Name></strong>
            <small>{labels[e.kind] || e.kind}
              {detail && <> · {detail}<Name id={e.related_id}>{e.related}</Name></>}
              {e.kind.startsWith("VAR") && (e.addition || e.info) && " · "+(e.addition || e.info)}
              {!e.side && " · "+e.team}
            </small>
          </div>
          {goal && e.result && <b className="rp-score">{e.result.replace("-","–")}</b>}
        </div>
      </li>;
    })}</ol></div>
  </>;
}

function Leaders({m}) {
  const rated=m.players.filter(p=>p.rating!=null).sort(rank);
  const star=m.players.find(p=>p.award) || rated[0];
  if(!star) return <p className="mx-muted">Ratings unavailable.</p>;
  const facts=[["goals","Goals"],["assists","Assists"],["chances_created","Chances created"],["saves","Saves"],["duels_won","Duels won"],["accurate_passes","Passes completed"]].filter(([k])=>star[k]>0).slice(0,3);
  return <>
    <div className="rp-star">
      <h3><Trophy size={16}/>{star.award?"Player of the match":"Highest rated"}</h3>
      <div className="rp-person"><ClubBadge team={m[star.side].name}/><Name id={star.player_id}>{star.name}</Name><Rating n={star.rating}/></div>
      <div className="rp-facts">{facts.map(([k,label])=><div key={k}><b>{star[k]}</b>{label}</div>)}</div>
    </div>
    {rated.filter(p=>p!==star).slice(0,3).map(p=><div className="rp-person" key={key(p)}>
      <ClubBadge team={m[p.side].name}/><Name id={p.player_id}>{p.name}</Name><Rating n={p.rating}/>
    </div>)}
  </>;
}

// the player's photo from the API's list, or a plain silhouette when there's none
export function Portrait({photos}) {
  const none=<UserRound fill="currentColor" strokeWidth={1.5}/>;
  return <span className="rp-photo" aria-hidden="true">
    <PlayerPhoto photos={photos} size={44} fallback={none}/>
  </span>;
}

function Pitch({m,side}) {
  const players=m.players.filter(p=>p.side===side);
  const starters=players.filter(p=>p.starter);
  const rows={};
  for(const p of starters) (rows[p.slot?.split(":")[0] || "?"] ??= []).push(p);
  const valid=starters.length===11 && !rows["?"] && rows[1]?.length===1;
  const lines=Object.values(rows);
  const formation=valid ? lines.slice(1).map(line=>line.length).join("–") : "";
  function marker(p) {
    const off=m.events.find(e=>e.kind==="substitution" && e.related_sportmonks_player_id===p.sportmonks_player_id);
    const flags=[p.captain?"C":"",p.goals>0?p.goals+"G":"",p.assists>0?p.assists+"A":"",p.red_cards || p.second_yellows?"RC":p.yellow_cards?"YC":"",off?"\u2193"+minute(off):""].filter(Boolean).join(" ");
    return <div className="rp-marker" key={key(p)}>
      <Name id={p.player_id}>
        <Portrait photos={p.photos}/>
        <Rating n={p.rating}/>
        <strong>{p.name.split(" ").at(-1)}</strong>
        <small>{flags}</small>
        <span className="rp-tip">{p.name} · {p.minutes ?? "—"} min · {p.goals ?? "—"} goals · {p.assists ?? "—"} assists</span>
      </Name>
    </div>;
  }
  return <section className="rp-team">
    <h3><ClubBadge team={m[side].name}/>{m[side].name}<span>{formation}</span></h3>
    {valid ? <div className="rp-pitch">{lines.reverse().map((line,i)=>
      <div key={i}>{(side==="home"?[...line].reverse():line).map(marker)}</div>)}</div>
      : <p className="mx-muted">Formation unavailable. Recorded players shown below.</p>}
    {valid && <h4>Substitutes used</h4>}
    {players.filter(p=>!valid || !p.starter).map(p=>{
      const entry=m.events.find(e=>e.kind==="substitution" && e.sportmonks_player_id===p.sportmonks_player_id);
      return <div className="rp-sub" key={key(p)}>
        <Portrait photos={p.photos}/>
        <Name id={p.player_id}>{p.name}</Name>
        <small>{entry ? "\u2191 "+minute(entry) : (p.minutes ?? "\u2014")+" min"}</small>
        <span><Rating n={p.rating}/></span>
      </div>;
    })}
  </section>;
}

function Lineups({m}) {
  const [team,setTeam]=useState(m.home.name);
  return <>
    <div className="rp-mobile"><Options label="Team" items={[m.home.name,m.away.name]} value={team} change={setTeam}/></div>
    <div className="rp-pitches rp-change" key={team}>{["home","away"].map(side=><div key={side} className={team===m[side].name?"":"rp-hide"}>
      <Pitch m={m} side={side}/></div>)}</div>
    <p className="mx-muted">C Captain · G Goals · A Assists · YC Yellow card · RC Red card · ↓ Off · ↑ On</p>
  </>;
}

const fields={
  Summary:{minutes:"Minutes",goals:"Goals",assists:"Assists",shots_total:"Shots",chances_created:"Chances created"},
  Attack:{shots_total:"Shots",shots_on_target:"On target",big_chances_missed:"Big chances missed",successful_dribbles:"Successful dribbles"},
  Passing:{passes:"Passes",accurate_passes:"Completed passes",key_passes:"Key passes",accurate_crosses:"Accurate crosses"},
  Defence:{tackles:"Tackles",interceptions:"Interceptions",clearances:"Clearances",ball_recoveries:"Recoveries"},
  Duels:{duels_won:"Duels won",aerials_won:"Aerials won"},
  Goalkeeping:{saves:"Saves",saves_inside_box:"Saves inside box",penalties_saved:"Penalties saved"}
};

function Statistics({m}) {
  return <>
    <StatsCompare m={m}/>
    {m.heatmap != null && <ErrorBoundary label="heatmap"><Heatmap m={m}/></ErrorBoundary>}
    {Object.entries(fields).slice(1).map(([group,metrics])=>{
      const rows=Object.entries(metrics).map(([k,label])=>{
        const totals=["home","away"].map(side=>{
          const group=m.players.filter(p=>p.side===side);
          return group.length>=11 && group.every(p=>p[k]!=null) ? group.reduce((sum,p)=>sum+p[k],0) : null;
        });
        return {label,totals};
      }).filter(r=>!r.totals.includes(null));
      return rows.length>0 && <details key={group} className="rp-group" open={group==="Attack"}>
        <summary>{group}</summary>
        <div className="rp-metrics">{rows.map(({label,totals:[a,b]})=><div className="mx-stat" key={label}>
          <b>{a}</b><span className="mx-stat-l">{label}</span><b>{b}</b>
          <span className="mx-stat-bar"><i style={{background:"var(--home)",width:a/(a+b||1)*100+"%"}}/><i style={{background:"var(--away)",width:b/(a+b||1)*100+"%"}}/></span>
        </div>)}</div>
      </details>;
    })}
    <p className="mx-muted">Additional categories sum recorded player stats. Only metrics with values for every listed player are shown.</p>
  </>;
}

function Players({m}) {
  const [team,setTeam]=useState("Both teams");
  const [group,setGroup]=useState("Summary");
  const [[sort,dir],setSort]=useState(["rating",-1]);
  const columns={rating:"Rating",...fields[group]};
  const rows=m.players.filter(p=>team==="Both teams" || team===m[p.side].name).sort((a,b)=>
    a[sort]==null ? (b[sort]==null?0:1) : b[sort]==null ? -1 : dir*(a[sort]-b[sort]));
  return <>
    <Options label="Team" items={["Both teams",m.home.name,m.away.name]} value={team} change={setTeam}/>
    <Options label="Metrics" items={Object.keys(fields)} value={group} change={g=>{setGroup(g);setSort(["rating",-1]);}}/>
    <div className="rp-scroll"><table key={[team,group].join("|")} className="rp-change"><thead><tr><th>Player</th>{Object.entries(columns).map(([k,label])=>
      <th key={k} aria-sort={sort===k?(dir===1?"ascending":"descending"):"none"}><button onClick={()=>setSort([k,sort===k?-dir:-1])}>{label}{sort===k?(dir===1?" ↑":" ↓"):""}</button></th>)}</tr></thead>
      <tbody key={sort+dir} className="rp-sort">{rows.map(p=><tr key={key(p)}><th scope="row"><div className="rp-person">
        <ClubBadge team={m[p.side].name}/><Name id={p.player_id}>{p.name}</Name>{p.award>0 && <Trophy size={14} aria-label="Player of the match"/>}
      </div></th><td><Rating n={p.rating}/></td>{Object.keys(fields[group]).map(k=><td key={k}>{p[k]??"—"}</td>)}</tr>)}</tbody>
    </table></div>
  </>;
}

export function History({m}) {
  const [filter,setFilter]=useState("All");
  const games=filter==="Home" || filter==="Away" ? m.meetings.filter(g=>g.home_team===m[filter.toLowerCase()].name)
    : m.meetings.slice(0,filter==="Last 5"?5:filter==="Last 10"?10:undefined);
  const biggest=[...games].sort((a,b)=>Math.abs(b.home_goals-b.away_goals)-Math.abs(a.home_goals-a.away_goals))[0];
  const total=games.reduce((sum,g)=>sum+g.home_goals+g.away_goals,0);
  const clean=name=>games.filter(g=>(g.home_team===name?g.away_goals:g.home_goals)===0).length;
  return <>
    <Options label="Previous meetings" items={["All","Home","Away","Last 5","Last 10"]} value={filter} change={setFilter}/>
    <p className="mx-muted">Before this match · {m.home.name} as the reference team · since 2020–21</p>
    <div key={filter} className="rp-change">
    {games.length>0 && <p className="rp-note">{(total/games.length).toFixed(2)} goals per game · Clean sheets {m.home.name} {clean(m.home.name)}, {m.away.name} {clean(m.away.name)}
      {biggest.home_goals!==biggest.away_goals && <> · Biggest win {biggest.home_team} {biggest.home_goals}–{biggest.away_goals} {biggest.away_team}</>}</p>}
    <Meetings m={{...m,meetings:games}}/></div>
  </>;
}

function MatchContext({m}) {
  const [home,away]=m.stats?.shots ?? [];
  const leader=home>away ? 0 : 1;
  const teams=[m.home,m.away];
  return <>
    {home!=null && away!=null && home!==away && m.score[leader]<m.score[1-leader] &&
      <p className="rp-note"><strong>Genie insight</strong> {teams[leader].name} lost despite taking {Math.abs(home-away)} more shots than {teams[1-leader].name}.</p>}
  </>;
}

export function Report({m,tab,open}) {
  const [home,away]=pairColours(m.home.name,m.away.name);
  const heading=(title,id)=><button className="rp-heading" onClick={()=>open(id)}>{title}<ArrowRight size={17}/></button>;
  const views={
    overview:<>
      <div className="rp-grid">
        <section>{heading("Key moments","timeline")}<Timeline m={m} summary/></section>
        <section>{heading("Top performers","players")}<Leaders m={m}/></section>
      </div>
      <section className="rp-block">{heading("Match stats","stats")}<StatsCompare m={m} compact/></section>
      <MatchContext m={m}/>
      <PlayedDifferently list={m.played_differently}/>
      <section className="rp-block"><h3 className="mx-h">Last five before kick-off</h3><FormStrip m={m}/></section>
    </>,
    timeline:<Timeline m={m}/>,lineups:<Lineups m={m}/>,stats:<Statistics m={m}/>,players:<Players m={m}/>,h2h:<History m={m}/>
  };
  return <div className="rp-body" style={{"--home":home,"--away":away}}>
    {!m.players.length && ["players","lineups"].includes(tab) ? <p className="mx-muted">No player records for this fixture.</p> : views[tab]}
  </div>;
}
