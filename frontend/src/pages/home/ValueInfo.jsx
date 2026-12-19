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
        <strong>The Genie's picks</strong> compare each player's Transfermarkt price with his performance value: what his current form, age and club strength point to. Player profiles may show a newer price.
        <span className="genie-scale">A player is listed only with 450+ minutes, and only when the whole likely range of his performance value sits above his price (undervalued) or below it (overvalued). Players whose price sits furthest outside that range rank first.</span>
        <span className="genie-scale"><strong>Plays like</strong> shows that range. It's a rough guide, not a price. <strong>Next price likely</strong> is the Genie's forecast for Transfermarkt's next update. Prices move slowly, so it's often close to today's. <strong>Mixed signal</strong> means the forecast doesn't back up the label. Select a player for the full picture.{asOf ? ` Model run for ${dayMonthYear(asOf)}.` : ""}</span>
      </span>
    </span>
  );
}
