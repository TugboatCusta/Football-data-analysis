import { useEffect, useId, useRef, useState } from "react";
import { Info, Sparkles } from "lucide-react";
import { shortDay } from "../../helpers/time.js";

// the "Genie's chances" label; clicking it opens what the Genie is and how good it is
export default function GenieInfo({ trainedUpTo }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const wrap = useRef(null);
  const button = useRef(null);

  // closes on Escape (focus goes back to the button) or on a click anywhere else
  useEffect(() => {
    if (!open) return;
    const onKey = e => { if (e.key === "Escape") { setOpen(false); button.current.focus(); } };
    const onDown = e => { if (!wrap.current.contains(e.target)) setOpen(false); };
    addEventListener("keydown", onKey);
    addEventListener("pointerdown", onDown);
    return () => { removeEventListener("keydown", onKey); removeEventListener("pointerdown", onDown); };
  }, [open]);

  return (
    <span className={`genie-t${open ? " open" : ""}`} ref={wrap}>
      <button ref={button} aria-expanded={open} aria-controls={id} onClick={() => setOpen(o => !o)}>
        <Sparkles size={14} strokeWidth={2.2} aria-hidden="true" />Genie's chances<Info size={14} strokeWidth={2.2} aria-hidden="true" />
      </button>
      <span className="genie-pop" id={id} role="region" aria-label="About the Genie" hidden={!open}>
        <strong>The Genie</strong> is FotGenie's match model, a random forest trained on results up to {shortDay(trainedUpTo + "T12:00:00")}.
        It gives each team's chance to win; open a fixture for the draw.
        <span className="genie-scale">For scale: picking the home team is right 43% of the time, the bookmakers' favourite 54%.</span>
        <span className="genie-scale">Analysis, not betting advice.</span>
      </span>
    </span>
  );
}
