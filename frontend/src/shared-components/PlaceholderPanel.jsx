// stands in for a data panel while the API loads, or says it couldn't load; keeps the layout steady
export default function PlaceholderPanel({ title, rows, status, style }) {
  return (
    <section className="panel" style={style}>
      <div className="panel-h"><h2>{title}</h2></div>
      {status === "error"
        ? <p className="panel-msg">Not available right now.</p>
        : (
          <div className="sk-rows" aria-hidden="true">
            {Array.from({ length: rows }, (_, i) => (
              <div className="sk-row" key={i}>
                <span className="sk" style={{ width: `${48 + (i * 17) % 34}%` }} />
                <span className="sk sk-end" />
              </div>
            ))}
          </div>
        )}
      {status === "loading" && <span className="visually-hidden">Loading {title.toLowerCase()}</span>}
    </section>
  );
}
