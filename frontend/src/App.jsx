import { useEffect, useRef, useState } from "react";
import TopBar from "./shared-components/TopBar.jsx";
import HomePage from "./pages/home/HomePage.jsx";
import MatchPage from "./pages/match/MatchPage.jsx";

// site shell: the top bar and the current page, picked from the address
export default function App() {
  const searchRef = useRef(null);
  const [address, setAddress] = useState(location.pathname + location.search);

  // in-app links and the browser's back/forward both change the page
  useEffect(() => {
    const onNav = () => setAddress(location.pathname + location.search);
    addEventListener("navigate", onNav);
    addEventListener("popstate", onNav);
    return () => { removeEventListener("navigate", onNav); removeEventListener("popstate", onNav); };
  }, []);

  const focusSearch = () => {
    searchRef.current?.focus({ preventScroll: true });
    scrollTo({ top: 0 }); // instant: keyboard shortcuts shouldn't animate
  };

  // Ctrl K (Cmd K on Mac) jumps to search
  useEffect(() => {
    const onKey = e => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); focusSearch(); }
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, []);

  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <TopBar onSearch={focusSearch} />
      {address.startsWith("/match?") ? <MatchPage key={address} /> : <HomePage searchRef={searchRef} />}
    </>
  );
}
