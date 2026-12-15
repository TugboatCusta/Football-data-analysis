// leagues list; only the Premier League for now
export default function LeaguesPanel({ style }) {
  return (
    <section className="panel" style={style}>
      <div className="panel-h"><h2>Leagues</h2></div>
      <a className="league on" href="/" aria-current="page"><span className="dot" />Premier League</a>
      <div className="league off"><span className="dot" />More leagues<span className="soon">Coming later</span></div>
      <div className="leagues-pad" />
    </section>
  );
}
