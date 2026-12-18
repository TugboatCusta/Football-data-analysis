import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { EASE_OUT, skipMotion } from "./motion.js";

// Keep the extra rows mounted until the collapse finishes. Reversing direction
// starts at the current height and cancels the previous completion callback.
export default function useExpandableTable(limit) {
  const wrap = useRef(null);
  const [expanded, setExpanded] = useState(false);
  const [rowsOpen, setRowsOpen] = useState(false);

  function toggle() {
    const el = wrap.current;
    const open = !expanded;
    const start = el.offsetHeight;
    el.getAnimations().forEach(animation => animation.cancel());
    setExpanded(open);
    if (skipMotion()) {
      setRowsOpen(open);
      return;
    }
    if (!rowsOpen) flushSync(() => setRowsOpen(true));
    const extra = [...el.querySelectorAll("tbody tr")].slice(limit);
    const end = open ? el.offsetHeight : el.offsetHeight - extra.reduce((h, row) => h + row.offsetHeight, 0);
    const resize = el.animate(
      [{ height: start + "px", overflow: "hidden" }, { height: end + "px", overflow: "hidden" }],
      { duration: open ? 200 : 160, easing: EASE_OUT },
    );
    if (!open) resize.onfinish = () => setRowsOpen(false);
    if (!rowsOpen) extra.forEach((row, i) => row.animate(
      [{ opacity: 0, transform: "translateY(-4px)" }, { opacity: 1, transform: "none" }],
      { duration: 150, delay: Math.min(i, 5) * 10, easing: EASE_OUT, fill: "backwards" },
    ));
  }

  return { wrap, expanded, rowsOpen, toggle };
}
