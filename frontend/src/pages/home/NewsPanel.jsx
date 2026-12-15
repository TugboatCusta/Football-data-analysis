import { Newspaper } from "lucide-react";

// empty until a news source is connected
export default function NewsPanel({ style }) {
  return (
    <section className="panel" style={style}>
      <div className="panel-h"><h2>News</h2></div>
      <div className="empty">
        <Newspaper size={22} strokeWidth={1.8} aria-hidden="true" />
        Team and player news will appear here once a news source is connected.
      </div>
    </section>
  );
}
