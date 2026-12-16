import { useEffect, useState } from "react";
import { Menu, Search, TrendingUp, X } from "lucide-react";
import { searchKey } from "../helpers/motion.js";

const LINKS = ["Matches", "Teams", "Players", "Transfers"];

// section pages are not built yet, so the links have no address
// frosted top bar; turns solid and shows a small search once the home banner scrolls away
export default function TopBar({ onSearch }) {
  const [solid, setSolid] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const onScroll = () => setSolid(scrollY > innerHeight * 0.35);
    addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => removeEventListener("scroll", onScroll);
  }, []);

  // close the phone menu with Escape
  useEffect(() => {
    if (!menuOpen) return;
    const onKey = e => { if (e.key === "Escape") setMenuOpen(false); };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [menuOpen]);

  return (
    <header className={`bar${solid ? " solid" : ""}${menuOpen ? " menu-open" : ""}`}>
      <a className="logo" href="/">
        <i><TrendingUp size={16} strokeWidth={2.4} aria-hidden="true" /></i>Your app name
      </a>
      <button className="mini-search" onClick={onSearch} tabIndex={solid ? 0 : -1} aria-hidden={!solid}>
        <Search size={16} aria-hidden="true" />Search teams and players<kbd>{searchKey}</kbd>
      </button>
      <nav className="nav" id="site-nav" aria-label="Sections">
        {LINKS.map(l => <a key={l} aria-disabled="true" title="Coming soon">{l}</a>)}
      </nav>
      <button className="menu" aria-label={menuOpen ? "Close menu" : "Open menu"} aria-expanded={menuOpen} aria-controls="site-nav" onClick={() => setMenuOpen(o => !o)}>
        {menuOpen ? <X size={22} aria-hidden="true" /> : <Menu size={22} aria-hidden="true" />}
      </button>
    </header>
  );
}
