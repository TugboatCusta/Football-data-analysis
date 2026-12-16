import { useEffect, useRef } from "react";
import TopBar from "./shared-components/TopBar.jsx";
import HomePage from "./pages/home/HomePage.jsx";

// site shell: the top bar and the current page (only the home page so far)
export default function App() {
  const searchRef = useRef(null);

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
      <HomePage searchRef={searchRef} />
    </>
  );
}
