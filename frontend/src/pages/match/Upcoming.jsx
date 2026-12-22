import { useState } from "react";
import { ArrowRight, Sparkles } from "lucide-react";
import { onLink, playerUrl } from "../../helpers/nav.js";
import { dayMonthYear } from "../../helpers/time.js";
import { matchPhase, useNow } from "../../helpers/matchday.js";
import { pairColours } from "../../helpers/clubColours.js";
import { percentages } from "../../helpers/predictions.js";
import { Club, FormStrip } from "./MatchParts.jsx";
import { Options, Portrait, History } from "./Report.jsx";
import Squads from "./Squads.jsx";
import "./upcoming.css";

export function Countdown({kickoff}) {
  const now=useNow(true);
  const seconds=Math.ceil((Date.parse(kickoff)-now)/1000);
  if (!Number.isFinite(seconds)) return null;
  if(seconds<=0) return <span className="up-clock">{matchPhase({kickoff},now)==="live"?"Live now":"Awaiting result"}</span>;
  const days=Math.floor(seconds/86400);
  const clock=[Math.floor(seconds/3600)%24,Math.floor(seconds/60)%60,seconds%60]
    .map(n=>String(n).padStart(2,"0")).join(":");
  return <span role="timer" className="up-clock">Kick-off in {days>0 && days+"d "}{clock}</span>;
}

const teams=m=>[m.home,m.away];
const fixed=n=>n==null?"—":Number(n).toFixed(2);
const price=n=>n==null?"—":"£"+Number(n).toFixed(1)+"m";

function Forecast({m,full=false}) {
  const p=m.prediction;
  if(!p) return <p className="mx-muted">No forecast has been published for this fixture yet.</p>;
  const [home,draw,away]=percentages(p,1);
  const outcomes=[["H",m.home.name,home],["D","Draw",draw],["A",m.away.name,away]];
  const sorted=[...outcomes].sort((a,b)=>b[2]-a[2]);
  const [key,name,chance]=sorted[0];
  const gap=Number((chance-sorted[1][2]).toFixed(1));
  return <>
    <div className="up-outcomes">{outcomes.map(([id,label,n])=>
      <div key={id} className={id===p.pick?"up-pick":""}><span>{label}</span><b>{n}%</b></div>)}</div>
    <div className="cbar" aria-hidden="true">{outcomes.map(([id,,n])=>
      <span key={id} style={{flexGrow:n}} className={id===p.pick?"on":""}/>)}</div>
    <p className="up-copy">{gap===0 ? "The two most likely outcomes are level." :
      <><strong>{key==="D"?"Draw":name+" win"}</strong> · {gap} percentage {gap===1?"point":"points"} ahead of {sorted[1][0]==="D"?"a draw":sorted[1][1]+" winning"}.</>}</p>
    {full && <section className="rp-block">
      <h3 className="mx-h">Team strength</h3>
      <div className="up-duo">{teams(m).map((t,i)=><div key={t.name}><Club name={t.name}/><b>{i?p.away_elo:p.home_elo} Elo</b></div>)}</div>
      <p className="up-copy">Elo tracks strength through past results and the strength of the opposition. Higher ratings indicate a stronger record.</p>
      <h3 className="mx-h">About this forecast</h3>
      <p className="up-copy">Genie’s random forest model was trained on {p.training_games?.toLocaleString("en-GB")} matches through {dayMonthYear(p.trained_up_to)}. The three probabilities describe possible results at full time.</p>
    </section>}
  </>;
}

function Insights({m}) {
  const facts=teams(m).map((team,i)=>{
    const v=team.preview.venue;
    if(!v) return null;
    const where=i?"away":"at home";
    if(v.losses===0) return team.name+" are unbeaten in "+v.games+" league games "+where+".";
    if(v.clean>=v.games/2) return team.name+" have kept "+v.clean+" clean sheets in "+v.games+" league games "+where+".";
    return team.name+" average "+fixed(v.scored)+" goals scored and "+fixed(v.conceded)+" conceded "+where+" across "+v.games+" games.";
  }).filter(Boolean);
  const latest=m.meetings[0];
  if(latest) facts.push("Last meeting · "+latest.home_team+" "+latest.home_goals+"–"+latest.away_goals+" "+latest.away_team+" · "+dayMonthYear(latest.date));
  return <section>
    <h3 className="mx-h"><Sparkles size={16} className="rp-green"/>Genie insights</h3>
    {facts.length ? <ul className="up-insights">{facts.map(f=><li key={f}>{f}</li>)}</ul> : <p className="mx-muted">No previous meetings or venue records available.</p>}
  </section>;
}

function Comparison({m}) {
  const [scope,setScope]=useState("Home vs away");
  const scopes={"Home vs away":"venue","Season":"season","Last 5":"recent"};
  const field=scopes[scope];
  const pair=teams(m).map(t=>t.preview[field]);
  // xG arrives after the score, so its average can cover fewer games
  const xgGap=teams(m).filter((t,i)=>pair[i]?.xg_games<pair[i]?.games)
    .map(t=>t.name+" "+t.preview[field].xg_games+" of "+t.preview[field].games);
  const metrics=[
    ["Points per game","points_per_game"],["Goals per game","scored"],
    ["Expected goals per game","xg"],["Conceded per game","conceded"],
    ["Expected goals against per game","xga"],["Clean sheets","clean"]
  ];
  return <>
    <Options items={Object.keys(scopes)} label="Team comparison" value={scope} change={setScope}/>
    <div className="rp-change" key={scope}>
      <div className="up-duo">{teams(m).map((t,i)=>{
        const record=pair[i];
        return <div key={t.name}><Club name={t.name}/><b>{record ? record.wins+"W · "+record.draws+"D · "+record.losses+"L" : "—"}</b>
          <small>{record?.games??0} games {field==="venue"?(i?"away":"at home"):""}</small></div>;
      })}</div>
      {metrics.map(([label,k])=>{
        const [a,b]=pair.map(v=>v?.[k]);
        const format=x=>k==="clean"?x??"—":fixed(x);
        return <div className="mx-stat" key={k}>
          <strong>{format(a)}</strong><span className="mx-stat-l">{label}</span><strong>{format(b)}</strong>
          {a!=null && b!=null && <span className="mx-stat-bar" aria-hidden="true">
            <i style={{background:"var(--home)",width:a/(a+b||1)*100+"%"}}/>
            <i style={{background:"var(--away)",width:b/(a+b||1)*100+"%"}}/>
          </span>}
        </div>;
      })}
      <p className="mx-muted">{m.season} Premier League · Lower conceded and expected goals against are better. A dash means data is unavailable.
        {xgGap.length>0 && " Games with expected goals so far: "+xgGap.join(", ")+"."}</p>
    </div>
  </>;
}

function Watch({m,fpl=false,compact=false}) {
  return <>
    <p className="mx-muted">{fpl ? "Season FPL points and current prices · xG and xA are season totals." :
      "Average match rating over each club’s last five league games · At least two rated appearances."}</p>
    <div className="up-watch">{teams(m).map(t=>{
      const list=fpl ? t.preview.players.filter(p=>p.fpl_points!=null).sort((a,b)=>b.fpl_points-a.fpl_points)
        : t.preview.players.filter(p=>p.rated>=2);
      return <section key={t.name}><Club name={t.name}/>
        {!list.length && <p className="mx-muted">No qualifying players.</p>}
        {list.slice(0,compact?2:6).map(p=>
          <a key={p.id} className="up-player" href={playerUrl(p.id)} onClick={onLink}>
            <Portrait photos={p.photos}/>
            <div><strong>{p.name}</strong><small>{p.position} · {fpl
              ? price(p.price)+" · "+fixed(p.xg)+" xG · "+fixed(p.xa)+" xA"
              : p.starts+(p.starts===1?" start":" starts")+" · "+(p.minutes??"—")+" min · "+(p.goals??"—")+" G · "+(p.assists??"—")+" A"}</small></div>
            <b>{fpl?p.fpl_points+" pts":fixed(p.rating)}</b>
          </a>)}
      </section>;
    })}</div>
  </>;
}

function Players({m,active}) {
  const [option,setOption]=useState("Recent form");
  return <>
    <Options items={["Recent form","FPL watchlist","Squads"]} label="Player view" value={option} change={setOption}/>
    {active && option!=="Squads" && <div key={option} className="rp-change"><Watch m={m} fpl={option==="FPL watchlist"}/></div>}
    {/* Start loading on the first Players visit, then retain both teams and the selected club. */}
    <div hidden={option!=="Squads"}>
      <Squads home={m.home.name} away={m.away.name}/>
    </div>
  </>;
}

export function Upcoming({m,tab,open,playersVisited}) {
  const [home,away]=pairColours(m.home.name,m.away.name);
  const heading=(title,id)=><button className="rp-heading" onClick={()=>open(id)}>{title}<ArrowRight size={17}/></button>;
  return <div className="rp-body" style={{"--home":home,"--away":away}}>
    <div key={tab} className="rp-change" hidden={tab==="players"}>
    {tab==="overview" && <>
      <div className="rp-grid">
        <section>{heading("Genie prediction","predictions")}<Forecast m={m}/></section>
        <Insights m={m}/>
      </div>
      <section className="rp-block">{heading("Recent form","team-stats")}<FormStrip m={m}/></section>
      <section className="rp-block">{heading("Players to watch","players")}<Watch m={m} compact/></section>
    </>}
    {tab==="predictions" && <><h3 className="rp-heading">Full-time probabilities</h3><Forecast m={m} full/></>}
    {tab==="team-stats" && <Comparison m={m}/>}
    {tab==="h2h" && <History m={m}/>}
    </div>
    {playersVisited && <div hidden={tab!=="players"} className="rp-change"><Players m={m} active={tab==="players"}/></div>}
  </div>;
}
