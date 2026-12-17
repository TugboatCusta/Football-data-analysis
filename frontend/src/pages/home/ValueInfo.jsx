import { useEffect, useId, useRef, useState } from "react";
import { Info } from "lucide-react";
import { dayMonthYear } from "../../helpers/time.js";

// the info button on the Transfer value panel: what the Genie's picks are and how much to trust them
export default function ValueInfo({ asOf }) {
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
    <span className={`val-info${open ? " open" : ""}`} ref={wrap}>
      <button ref={button} type="button" aria-label="About the Genie's picks" aria-expanded={open} aria-controls={id}
        onClick={() => setOpen(o => !o)}>
        <Info size={16} strokeWidth={2.2} aria-hidden="true" />
      </button>
      <span className="genie-pop" id={id} role="region" aria-label="About the Genie's picks" hidden={!open}>
        <strong>The Genie's picks</strong> compare each player's Transfermarkt value with the Genie's own value, worked out from this season's football against players priced alike.
        <span className="genie-scale">A player is listed only with 450+ minutes, and only when the Genie's whole likely range sits above his price (undervalued) or below it (overvalued).</span>
        <span className="genie-scale">In past seasons, an undervalued player's price rose at the next update 70% of the time, against 35% for similar players.{asOf ? ` As of ${dayMonthYear(asOf)}.` : ""}</span>
      </span>
    </span>
  );
}
