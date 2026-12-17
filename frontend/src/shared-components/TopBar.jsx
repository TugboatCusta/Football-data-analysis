import { useEffect, useRef, useState } from "react";
import { Menu, Search, TrendingUp, X } from "lucide-react";
import { searchKey } from "../helpers/motion.js";
import { onLink } from "../helpers/nav.js";

const LINKS = ["Matches", "Teams", "Players", "Transfers"];

// frosted top bar; turns solid and shows a small search once the home banner scrolls away
export default function TopBar({ onSearch, home }) {
  const menu = useRef(null);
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
    const onKey = e => {
      if (e.key === "Escape") {
        setMenuOpen(false);
        menu.current?.focus();
      }
    };
    const closeOutside = e => {
      if (!menu.current?.parentElement.contains(e.target)) setMenuOpen(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("focusin", closeOutside);
    addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("focusin", closeOutside);
      removeEventListener("keydown", onKey);
    };
  }, [menuOpen]);

  return (
    <header className={`bar${solid || !home ? " solid" : ""}${menuOpen ? " menu-open" : ""}`}>
      <a className="logo" href="/">
        <i><TrendingUp size={16} strokeWidth={2.4} aria-hidden="true" /></i>FotGenie
      </a>
      <button className="mini-search" onClick={onSearch} tabIndex={solid || !home ? 0 : -1} aria-hidden={!solid && home}>
        <Search size={16} aria-hidden="true" />Search teams and players<kbd>{searchKey}</kbd>
      </button>
      <button ref={menu} className="menu" aria-label={menuOpen ? "Close menu" : "Open menu"} aria-expanded={menuOpen} aria-controls="site-nav" onClick={() => setMenuOpen(o => !o)}>
        {menuOpen ? <X size={22} aria-hidden="true" /> : <Menu size={22} aria-hidden="true" />}
      </button>
      <nav className="nav" id="site-nav" aria-label="Sections">
        {LINKS.map(l => l === "Teams" || l === "Matches"
          ? <a key={l} href={"/" + l.toLowerCase()}
              aria-current={location.pathname === "/" + l.toLowerCase() ? "page" : undefined}
              onClick={e=>{setMenuOpen(false);onLink(e);}}>{l}</a>
          : <a key={l} aria-disabled="true" title="Coming soon">{l}</a>)}
      </nav>
    </header>
  );
}
