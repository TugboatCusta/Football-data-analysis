import { useState } from "react";
import { allClubs, logoUrl } from "../data/clubs.js";
import { readableInk } from "../helpers/clubColours.js";

// one-colour crests too dark to see on the app's background; index.css shows them in white
const DARK = new Set(["TOT"]);

// The largest crest is 82 CSS pixels. Use the 256px WebP for high-density
// screens and fall back to the original PNG for clubs without a web version.
export default function ClubBadge({ team }) {
  const [failed, setFailed] = useState([]);
  const club = allClubs[team];
  if (!club) return null;
  const [code, bg, fg] = club;

  const src = [`/logos/web/${code}.webp`, logoUrl(code)].find(url => !failed.includes(url));
  if (!src) {
    return <span className="chip" style={{ background: bg, color: readableInk(bg, fg) }} aria-hidden="true">{code}</span>;
  }
  return (
    <span className={"chip crest" + (DARK.has(code) ? " dark" : "")} aria-hidden="true">
      <img src={src} alt="" width="24" height="24" loading="lazy" decoding="async" onError={() => setFailed(prev => [...prev, src])} />
    </span>
  );
}
