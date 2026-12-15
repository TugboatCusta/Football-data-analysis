import { useState } from "react";
import { Search } from "lucide-react";
import ClubBadge from "./ClubBadge.jsx";

// type-ahead over teams and players; arrow keys move the highlight, Escape clears
export default function SearchBox({ items, inputRef }) {
  const [q, setQ] = useState("");
  const [hl, setHl] = useState(0);
  const [open, setOpen] = useState(false);

  const s = q.trim().toLowerCase();
  const matches = s ? items.filter(i => i.name.toLowerCase().includes(s)).slice(0, 6) : [];
  const active = Math.min(hl, Math.max(matches.length - 1, 0));
  const showing = open && s !== "";

  const onKey = e => {
    if (e.key === "ArrowDown") { setHl(Math.min(active + 1, matches.length - 1)); e.preventDefault(); }
    if (e.key === "ArrowUp") { setHl(Math.max(0, active - 1)); e.preventDefault(); }
    if (e.key === "Escape") { setQ(""); setOpen(false); }
  };

  return (
    <div className="search">
      <label className="search-field">
        <Search size={20} className="search-icon" aria-hidden="true" />
        <input
          ref={inputRef}
          type="search"
          placeholder="Search any team or player"
          autoComplete="off"
          role="combobox"
          aria-label="Search any team or player"
          aria-expanded={showing}
          aria-controls="search-results"
          aria-activedescendant={showing && matches.length ? `sr-${active}` : undefined}
          value={q}
          onChange={e => { setQ(e.target.value); setHl(0); setOpen(true); }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          onKeyDown={onKey}
        />
        <kbd>Ctrl K</kbd>
      </label>
      <div className={`results${showing ? " open" : ""}`} id="search-results" role="listbox" aria-label="Search results">
        {matches.length ? matches.map((m, k) => (
          <a href="#" key={m.name} id={`sr-${k}`} role="option" aria-selected={k === active} className={k === active ? "hl" : ""} onMouseEnter={() => setHl(k)}>
            <ClubBadge team={m.club} />{m.name}<small>{m.kind}</small>
          </a>
        )) : <div className="none">No team or player called "{q.trim()}". Try a surname or club name.</div>}
      </div>
    </div>
  );
}
