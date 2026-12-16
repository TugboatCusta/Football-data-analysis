import { Newspaper } from "lucide-react";

// empty until a news source is connected
export default function NewsPanel() {
  return (
    <section className="panel">
      <div className="panel-h"><h2>News</h2></div>
      <div className="empty">
        <Newspaper size={22} strokeWidth={1.8} aria-hidden="true" />
        Team and player news will appear here once a news source is connected.
      </div>
    </section>
  );
}
