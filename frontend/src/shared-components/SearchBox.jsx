import { useState } from "react";
import { Search } from "lucide-react";
import { searchKey } from "../helpers/motion.js";
import ClubBadge from "./ClubBadge.jsx";

// type-ahead over teams and players; arrow keys move the highlight, Enter picks, Escape clears
export default function SearchBox({ items, inputRef }) {
  const [q, setQ] = useState("");
  const [hl, setHl] = useState(0);
  const [open, setOpen] = useState(false);

  const s = q.trim().toLowerCase();
  const matches = s ? items.filter(i => i.name.toLowerCase().includes(s)).slice(0, 6) : [];
  const active = Math.min(hl, Math.max(matches.length - 1, 0));
  const showing = open && s !== "";

  // no team or player pages yet, so picking a result fills it into the box
  const pick = m => { setQ(m.name); setOpen(false); };

  const onKey = e => {
    if (e.key === "ArrowDown") { setHl(Math.min(active + 1, matches.length - 1)); setOpen(true); e.preventDefault(); }
    if (e.key === "ArrowUp") { setHl(Math.max(0, active - 1)); e.preventDefault(); }
    if (e.key === "Enter" && showing && matches.length) { pick(matches[active]); e.preventDefault(); }
    if (e.key === "Escape") { setQ(""); setOpen(false); }
  };

  return (
    <div className="search">
      <label className="search-field">
        <Search size={20} className="search-icon" aria-hidden="true" />
        <input
          ref={inputRef}
          type="search"
          name="q"
          placeholder="Search any team or player…"
          autoComplete="off"
          spellCheck={false}
          role="combobox"
          aria-label="Search any team or player"
          aria-expanded={showing}
          aria-controls="search-results"
          aria-activedescendant={showing && matches.length ? `sr-${active}` : undefined}
          value={q}
          onChange={e => { setQ(e.target.value); setHl(0); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setOpen(false)}
          onKeyDown={onKey}
        />
        <kbd>{searchKey}</kbd>
      </label>
      {/* mousedown is cancelled so the input keeps focus and the click lands */}
      <div className={`results${showing ? " open" : ""}`} id="search-results" role="listbox" aria-label="Search results" onMouseDown={e => e.preventDefault()}>
        {matches.length ? matches.map((m, k) => (
          <div key={m.name} id={`sr-${k}`} role="option" aria-selected={k === active} className={`result${k === active ? " hl" : ""}`} onMouseEnter={() => setHl(k)} onClick={() => pick(m)}>
            <ClubBadge team={m.club} />{m.name}<small>{m.kind}</small>
          </div>
        )) : <div className="none">No team or player called “{q.trim()}”. Try a surname or club name.</div>}
      </div>
    </div>
  );
}
