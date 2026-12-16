import { useState } from "react";
import { allClubs, logoUrl } from "../data/clubs.js";
import { readableInk } from "../helpers/clubColours.js";

// club logo, or a colour badge with the club code when the logo file is missing
export default function ClubBadge({ team }) {
  const [missing, setMissing] = useState(false);
  const club = allClubs[team];
  if (!club) return null;
  const [code, bg, fg] = club;

  if (missing) {
    return <span className="chip" style={{ background: bg, color: readableInk(bg, fg) }} aria-hidden="true">{code}</span>;
  }
  return (
    <span className="chip crest" aria-hidden="true">
      <img src={logoUrl(code)} alt="" width="24" height="24" loading="lazy" onError={() => setMissing(true)} />
    </span>
  );
}
