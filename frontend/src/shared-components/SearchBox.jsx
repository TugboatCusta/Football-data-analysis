import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { searchKey } from "../helpers/motion.js";
import { navigate } from "../helpers/nav.js";
import ClubBadge from "./ClubBadge.jsx";

const fold = t => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ø/gi, "o").toLowerCase();

// type-ahead over teams and players; arrow keys move the highlight, Enter picks, Escape clears
export default function SearchBox({ items: raw, inputRef, playerStatus, loadPlayers }) {
  const items = useMemo(() => raw.map(i => ({ ...i, keys: [i.name, i.short_name].filter(Boolean).map(fold) })), [raw]);
  const [q, setQ] = useState("");
  const [hl, setHl] = useState(0);
  const [open, setOpen] = useState(false);

  // accents don't count, so "odegaard" finds Ødegaard and "fernandes" finds Fernandes
  const s = fold(q.trim());
  const matches = s ? items.filter(i => i.keys.some(k => k.includes(s))).slice(0, 6) : [];
  const active = Math.max(0, Math.min(hl, matches.length - 1));
  const showing = open && s !== "";
  const notice = playerStatus === "loading" ? "Loading players…"
    : playerStatus === "error" ? "Player search unavailable. You can still search teams."
    : !matches.length ? `No team or player called “${q.trim()}”. Try a surname or club name.` : "";

  const pick = m => {
    if (m.url) { setQ(""); setOpen(false); navigate(m.url); return; }
    setQ(m.name); setOpen(false);
  };

  const onKey = e => {
    if (e.nativeEvent.isComposing || (!matches.length && e.key !== "Escape")) return;
    if (e.key === "ArrowDown") { setHl(Math.min(active + 1, matches.length - 1)); setOpen(true); e.preventDefault(); }
    if (e.key === "ArrowUp") { setHl(Math.max(0, active - 1)); e.preventDefault(); }
    if (e.key === "Enter" && showing && matches.length) { pick(matches[active]); e.preventDefault(); }
    if (e.key === "Escape") { setQ(""); setOpen(false); }
  };

  return (
    <div className="search">
      <div className="search-field">
        <label className="search-entry">
          <Search size={20} className="search-icon" aria-hidden="true" />
          <input
            ref={inputRef}
            type="search"
            name="q"
            placeholder="Search any team or player…"
            autoComplete="off"
            spellCheck={false}
            role="combobox"
            aria-autocomplete="list"
            aria-label="Search any team or player"
            aria-expanded={showing}
            aria-controls="search-results"
            aria-activedescendant={showing && matches.length ? `sr-${active}` : undefined}
            value={q}
            onChange={e => { setQ(e.target.value); setHl(0); setOpen(true); }}
            onFocus={() => {
              setOpen(true);
              if (playerStatus === "idle") loadPlayers();
            }}
            onBlur={() => setOpen(false)}
            onKeyDown={onKey}
          />
          {playerStatus !== "error" && <kbd>{searchKey}</kbd>}
        </label>
        {playerStatus === "error" && (
          <button className="search-retry" type="button" onClick={() => { inputRef.current?.focus(); loadPlayers(); }}>Retry player search</button>
        )}
      </div>
      {/* mousedown is cancelled so the input keeps focus and the click lands */}
      <div className={`results${showing ? " open" : ""}`} id="search-results" role="listbox" aria-label="Search results" onMouseDown={e => e.preventDefault()}>
        {matches.map((m, k) => (
          <div key={m.url ?? m.name} id={`sr-${k}`} role="option" aria-selected={k === active} className={`result${k === active ? " hl" : ""}`} onMouseEnter={() => setHl(k)} onClick={() => pick(m)}>
            <ClubBadge team={m.club} />{m.name}<small>{m.kind === "Player" && m.club ? m.club : m.kind}</small>
          </div>
        ))}
        {notice && <div className="none" role="option" aria-disabled="true">{notice}</div>}
      </div>
      <span className="visually-hidden" role="status">{showing && (notice || `${matches.length} results shown`)}</span>
    </div>
  );
}
