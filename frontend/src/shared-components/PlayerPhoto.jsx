import { useState } from "react";

// A player's photo from the API's list, best first: the Premier League's own headshot for players in this
// season's squads, Sportmonks' for the rest. A URL that fails is skipped; when none load, the fallback shows.
// data-kind lets CSS crop the Premier League's upper-body shot down to the face.
// priority: the photo is at the top of the page, so fetch it straight away instead of lazily
export default function PlayerPhoto({ photos = [], size, fallback = null, priority = false }) {
  const [failed, setFailed] = useState([]);
  const src = photos.find(u => !failed.includes(u));
  if (!src) return fallback;
  return (
    <img className="player-photo" src={src} alt="" width={size} height={size} loading={priority ? "eager" : "lazy"} fetchPriority={priority ? "high" : "auto"} decoding="async"
      data-kind={src.includes("premierleague") ? "pl" : "sm"}
      onError={() => setFailed(f => [...f, src])} />
  );
}
