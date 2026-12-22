import { useEffect, useState } from "react";
import { ArrowRight, ChevronLeft, ArrowDownLeft, ArrowUpRight } from "lucide-react";
import { clubs } from "../../data/clubs.js";
import { euros, getJson } from "../../helpers/api.js";
import { dayMonthYear, kickTime, shortDay } from "../../helpers/time.js";
import { teamUrl, playerUrl, matchUrl, onLink, onBack, navigate } from "../../helpers/nav.js";
import ClubBadge from "../../shared-components/ClubBadge.jsx";
import Footer from "../../shared-components/Footer.jsx";
import { SquadTable } from "../match/Squads.jsx";
import { Options, Portrait } from "../match/Report.jsx";
import LeagueTable from "../league/LeagueTable.jsx";
import StyleTags from "../../shared-components/StyleTags.jsx";
import useStyles from "../../helpers/styles.js";
import StyleTab from "./style/StyleTab.jsx";
import { headline } from "./style/headline.js";
import "./team.css";
import ErrorBoundary from "../../shared-components/ErrorBoundary.jsx";

const tabs=["Overview","Style of play","Fixtures","Squad","Stats","Standings","Transfers","History"];
const names=Object.keys(clubs).sort();
// "Style of play" is ?tab=style-of-play
const slug=tab=>tab.toLowerCase().replaceAll(" ","-");
const signed=n=>n>0?"+"+n:String(n);
const fee=n=>n==null?"Unknown":euros(n);
const currency=new Intl.NumberFormat("en-GB",{style:"currency",currency:"EUR",maximumFractionDigits:0});

function useData(path){
  const [state,set]=useState({});
  const [attempt,retry]=useState(0);
  useEffect(()=>{
    if(!path) return;
    const controller=new AbortController();
    getJson(path,controller.signal).then(data=>{if(!controller.signal.aborted)set({path,data});})
      .catch(()=>{if(!controller.signal.aborted)set({path,error:true});});
    return ()=>controller.abort();
  },[path,attempt]);
  return state.path===path && state.data ? state.data :
    <div className="mx-pad mx-panel" role="status">{state.path===path && state.error ?
      <button className="retry" onClick={()=>{set({});retry(attempt+1);}}>Couldn’t load this view. Try again</button> : "Loading…"}</div>;
}

function Season({items,value,change}){
  return <select aria-label="Season" value={value} onChange={e=>change(e.target.value)}>
    {items.map(x=><option key={x}>{x}</option>)}
  </select>;
}

function Directory(){
  return <section className="crestwall">
      <h1>Premier League teams</h1>
      <div>{names.map(n=><a key={n} href={teamUrl(n)} onClick={onLink}><ClubBadge team={n}/>{n}</a>)}</div>
    </section>;
}

function MetricRow({items}){
  return <dl className="tm-metrics">{items.map(([label,value])=>
    <div key={label}><dt>{label}</dt><dd>{value ?? "—"}</dd></div>
  )}</dl>;
}

function Game({g,team}){
  const home=g.home===team;
  const result=g.hg===g.ag?"D":(g.hg>g.ag)===home?"W":"L";
  const opponent=home?g.away:g.home;
  const date=g.kickoff?shortDay(g.kickoff):g.date?dayMonthYear(g.date):"TBC";
  return <a className="tm-game" href={matchUrl(g.home,g.away,g.finished?g.date:null)} onClick={onLink}>
    <time>{date}</time><ClubBadge team={opponent}/><strong>{opponent} <small>{home?"H":"A"}</small></strong>
    <b>{g.finished?(home?g.hg+"–"+g.ag:g.ag+"–"+g.hg):g.kickoff?kickTime(g.kickoff):"TBC"}</b>
    {g.finished?<span className={result}>{result}</span>:<ArrowRight size={15}/>}
  </a>;
}

function Overview({data:d,show}){
  const style=useStyles()?.teams[d.team];
  const current=d.fixtures.filter(g=>g.season===d.season);
  const upcoming=current.filter(g=>!g.finished);
  const recent=current.filter(g=>g.finished).slice(-5).reverse();
  const heading=(title,tab)=><button className="rp-heading" onClick={()=>show(tab)}>{title}<ArrowRight size={16}/></button>;
  return <div className="tm-grid">
    <section>
      {heading("Next fixture","Fixtures")}
      {upcoming.length?<Game g={upcoming[0]} team={d.team}/>:<p className="mx-muted">No upcoming league fixtures.</p>}
      <div className="rp-block">{heading("Recent results","Results")}
        {recent.map(g=><Game key={g.date} g={g} team={d.team}/>)}
        {!recent.length && <p className="mx-muted">No results this season.</p>}
      </div>
    </section>
    <section>
      {heading("Players in form","Squad")}
      <p className="mx-muted">Sportmonks ratings · last five league games · at least two ratings</p>
      {d.leaders.map(p=><a className="tm-person" key={p.id} href={playerUrl(p.id)} onClick={onLink}>
        <Portrait photos={p.photos}/><div>{p.name}<small>{p.position} · {p.minutes} min</small></div><b>{Number(p.rating).toFixed(2)}</b>
      </a>)}
      {!d.leaders.length && <p>No qualifying players.</p>}
      <div className="rp-block">{heading("Season record","Stats")}
        {d.stats.Season && <MetricRow items={[["Wins",d.stats.Season.wins],["Draws",d.stats.Season.draws],["Losses",d.stats.Season.losses]]}/>}
      </div>
      {/* last, so nothing below it moves when the styles arrive */}
      {style && <div className="rp-block">{heading("Style of play","Style of play")}
        <p className="tm-style">{headline(d.team,style.tags)}</p>
      </div>}
    </section>
  </div>;
}

function Fixtures({data:d,initial}){
  const seasons=d.seasons.filter(s=>d.fixtures.some(g=>g.season===s));
  const [season,set]=useState(seasons[0]);
  const [filter,pick]=useState(seasons[0]===d.season?initial:"Results");
  const current=season===d.season;
  const games=d.fixtures.filter(g=>g.season===season && g.finished===(filter==="Results"));
  if(filter==="Results") games.reverse();
  return <>
    <div className="tm-tools"><Options items={current?["Upcoming","Results"]:["Results"]} label="Fixtures" value={filter} change={pick}/>
      <Season items={seasons} value={season} change={s=>{set(s);pick(s===d.season?"Upcoming":"Results");}}/></div>
    <p className="mx-muted">Scores show {d.team} first · H home · A away · Kick-off times are local to you</p>
    <div className="rp-change" key={season+filter}>{games.map(g=><Game key={g.home+g.away} g={g} team={d.team}/>)}
      {!games.length && <p>No matches in this selection.</p>}</div>
  </>;
}

function Transfers({data:d}){
  const [season,set]=useState(d.sportmonks_transfer_dates?.[d.season]?d.season:(d.seasons[1]??d.season));
  const synced=d.sportmonks_transfer_dates?.[season];
  const [filter,pick]=useState("All");
  const moves=d.transfers.filter(t=>t.season===season.slice(2).replace("-","/"));
  const total=incoming=>{
    const known=moves.filter(t=>t.incoming===incoming && (t.fee!=null || t.kind==="Free Transfer"));
    return known.length?known.reduce((sum,t)=>sum+(t.kind==="Free Transfer"?0:Number(t.fee)),0):null;
  };
  const spent=total(true),received=total(false);
  const unknown=moves.filter(t=>t.fee==null && t.kind!=="Free Transfer").length;
  const shown=moves.filter(t=>filter==="All" || t.incoming===(filter==="Arrivals"));
  return <>
    <div className="tm-tools"><h2>Transfer activity</h2><Season items={d.seasons} value={season} change={s=>{set(s);pick("All");}}/></div>
    <p className="tm-source">{synced
      ? <>Sportmonks · Completed moves from 1 July {season.slice(0,4)} through {dayMonthYear(synced)}. We inferred the currency (€) from published fees. Net spend is recorded spend minus income.</>
      : <>Transfermarkt · Only players linked to the Premier League since 2020–21 are included. {season===d.season && "Partial season. "}Net spend subtracts recorded income from recorded spend. €0 can include a loan return.</>}</p>
    <div key={season} className="rp-change">
      <MetricRow items={[["Recorded spend",spent==null?"—":fee(spent)],["Recorded income",received==null?"—":fee(received)],["Net spend",spent==null||received==null?"—":fee(spent-received)]]}/>
      <p className="mx-muted">{moves.length} moves{synced && <> · {moves.filter(t=>t.incoming).length} arrivals · {moves.filter(t=>!t.incoming).length} departures · {moves.filter(t=>t.kind==="Loan").length} loans</>} · {unknown} unknown {unknown===1?"fee":"fees"} excluded{moves.length>0 && " · Latest record "+dayMonthYear(moves[0].date)}</p>
      <Options items={["All","Arrivals","Departures"]} label="Movement" value={filter} change={pick}/>
      <div key={filter} className="rp-change">
        {shown.map((t,i)=><div className="tm-move" key={i}>
          <time>{dayMonthYear(t.date)}</time>
          {t.incoming?<ArrowDownLeft className="rp-green" aria-label="Arrival" size={18}/>:<ArrowUpRight aria-label="Departure" size={18}/>}
          <div>{t.id?<a href={playerUrl(t.id)} onClick={onLink}>{t.name}</a>:t.name}
            <small>{t.kind && t.kind+" · "}{t.incoming?"From ":"To "}{t.other||"Unknown club"}</small></div>
          <strong title={t.kind==="Free Transfer"?"Free transfer":t.fee==null?"Fee not recorded":currency.format(t.fee)}>
            {t.kind==="Free Transfer"?"Free":fee(t.fee)}
          </strong>
        </div>)}
        {!shown.length && <p>No matching records in this dataset.</p>}
      </div>
    </div>
  </>;
}

function Stats({data:d}){
  const [view,set]=useState("Season");
  const v=d.stats[view];
  return <>
    <Options label="Statistics" items={Object.keys(d.stats)} value={view} change={set}/>
    {v?<div key={view} className="rp-change">
      <MetricRow items={[["Played",v.games],["Won",v.wins],["Drawn",v.draws],["Lost",v.losses]]}/>
      <h3>Attack & defence</h3>
      {[["Goals scored",v.scored],["Expected goals",v.xg],["Goals conceded",v.conceded],["Expected goals against",v.xga]].map(([label,n])=>
        <div key={label} className="tm-stat"><span>{label}</span>
          <div><i style={{width:(n??0)/Math.max(1,v.scored,v.xg,v.conceded,v.xga)*100+"%"}}/></div><b>{n?.toFixed(2)??"—"}</b></div>)}
      <p className="mx-muted">Per league game · {v.clean} clean sheets · {v.points_per_game} points per game
        {v.xg_games<v.games && " · expected goals from "+v.xg_games+" of "+v.games+" games so far"}</p>
    </div>:<p>No results recorded.</p>}
  </>;
}

function Standings({data:d}){
  const [view,set]=useState("all");
  const rows=useData("/table?view="+view);
  return Array.isArray(rows)?<LeagueTable rows={rows} season={d.season} current view={view} onView={set} highlight={d.team}/>:rows;
}

function History({data:d}){
  return <>
    <h2>Premier League history</h2>
    <p className="mx-muted">Since 2020–21 · Current season in progress · Points after deductions</p>
    <table className="tm-history"><thead><tr>{["Season","Rank","P","W","D","L","GD","Pts"].map(k=><th key={k}>{k}</th>)}</tr></thead>
      <tbody>{d.history.map(r=><tr key={r.season}><th scope="row">{r.season}</th><td>{r.position}</td><td>{r.played}</td><td>{r.won}</td><td>{r.drawn}</td><td>{r.lost}</td><td>{signed(r.goal_difference)}</td><td>{r.points}</td></tr>)}</tbody>
    </table>
  </>;
}

function Profile({team}){
  const d=useData("/team?"+new URLSearchParams({name:team}));
  const [section,setSection]=useState(()=>{
    const requested=new URLSearchParams(location.search).get("tab");
    return [...tabs,"Results"].find(t=>slug(t)===requested) ?? "Overview";
  });
  const show=next=>{
    const url=new URL(location.href);
    if(next==="Overview") url.searchParams.delete("tab");
    else url.searchParams.set("tab",slug(next));
    history.replaceState(history.state,"",url);
    setSection(next);
  };
  const tab=section==="Results"?"Fixtures":section;
  // fetched once the page is up, not when the tab opens, so the tab opens on its content and not on "Loading…"
  const league=useData(d.team && "/styles"),club=useData(d.team && "/team/style?"+new URLSearchParams({name:d.team}));
  if(!d.team) return d;
  const row=d.history.find(r=>r.season===d.season);
  const panels={Overview:<Overview data={d} show={show}/>,"Style of play":!league.teams?league:club.team?<StyleTab styles={league} d={club}/>:club,Fixtures:<Fixtures data={d} initial={section==="Results"?"Results":"Upcoming"}/>,Squad:<div className="sq-wrap"><SquadTable squad={d.squad}/></div>,
    Stats:<Stats data={d}/>,Standings:<Standings data={d}/>,Transfers:<Transfers data={d}/>,History:<History data={d}/>};
  return <div className="mx-panel report" style={{"--club":clubs[team]?.[1]??"#36d27a"}}>
    <header className="tm-head">
      <span className="mx-crest"><ClubBadge team={team}/></span>
      <div><small>Premier League · {d.season}</small><div className="tm-name"><h1>{d.club}</h1><StyleTags team={d.team} full/></div>
        <div className="tm-form" aria-label="Last five, oldest first">{[...(row?.form??"")].map((v,i)=><b key={i} className={v}>{v}</b>)}</div>
      </div>
      {row && <MetricRow items={[["Rank",row.position],["Played",row.played],["GD",signed(row.goal_difference)],["Points",row.points]]}/>}
    </header>
    <nav className="mx-tabs" aria-label="Team sections">{tabs.map(t=><button key={t} aria-pressed={tab===t} onClick={()=>show(t)}>{t}</button>)}</nav>
    <div key={tab} className={tab==="Standings"?"rp-change":"rp-body"}><ErrorBoundary resetKey={tab}>{panels[tab]}</ErrorBoundary></div>
  </div>;
}

export default function TeamPage(){
  const name=new URLSearchParams(location.search).get("name");
  function switchClub(club){
    const params=new URLSearchParams({name:club});
    const tab=new URLSearchParams(location.search).get("tab");
    if([...tabs,"Results"].some(t=>slug(t)===tab)) params.set("tab",tab);
    navigate("/team?"+params);
  }
  const returnUrl=name && (history.state?.homeReturn || history.state?.matchReturn);
  const back=returnUrl ? onBack : onLink;
  useEffect(()=>{document.title=(name||"Teams")+" · FotGenie";return ()=>{document.title="FotGenie · Premier League";};},[name]);
  return <><main id="main" className="mx-page tm-page">
    <div className="tm-tools"><a className="mx-back" href={returnUrl || (name?"/teams":"/")} onClick={back}><ChevronLeft size={16}/>{returnUrl?"Back":name?"Teams":"Home"}</a>
      {name && <select aria-label="Switch club" value={name} onChange={e=>switchClub(e.target.value)}>
        {[...new Set([name,...names])].sort().map(n=><option key={n}>{n}</option>)}</select>}</div>
    {name?<Profile team={name}/>:<Directory/>}
  </main><Footer/></>;
}
