import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { onLink } from "../helpers/nav.js";
import "./hint.css";

const GAP = 8, EDGE = 12;

// A button or link with a small pop-up. Mouse hover and keyboard focus open it. Phones have no hover, so a tap
// opens it on a button; on a link a tap just follows the link.
export default function Hint({ tip, href, className, label, wide, children }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const trigger = useRef(null);
  const box = useRef(null);
  const timer = useRef(0);
  const later = (value, ms) => { clearTimeout(timer.current); timer.current = setTimeout(() => setOpen(value), ms); };
  useEffect(() => () => clearTimeout(timer.current), []);

  // drawn on the page body, because panels cut off anything that sticks out; flips above when there's no room below
  useLayoutEffect(() => {
    if (!open) return;
    const b = trigger.current.getBoundingClientRect(), el = box.current;
    const { offsetWidth: w, offsetHeight: h } = el;
    const left = Math.max(EDGE, Math.min(b.left + b.width / 2 - w / 2, document.documentElement.clientWidth - w - EDGE));
    const above = b.bottom + GAP + h > innerHeight - EDGE && b.top - GAP - h > EDGE;
    el.style.left = left + "px";
    el.style.top = (above ? b.top - GAP - h : b.bottom + GAP) + "px";
    el.style.transformOrigin = `${b.left + b.width / 2 - left}px ${above ? "100%" : "0"}`;
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const close = () => { clearTimeout(timer.current); setOpen(false); };
    const onKey = e => { if (e.key === "Escape") close(); };
    const onDown = e => { if (!trigger.current.contains(e.target)) close(); };
    addEventListener("keydown", onKey);
    addEventListener("pointerdown", onDown);
    addEventListener("scroll", close, { passive: true, capture: true });
    addEventListener("resize", close);
    return () => {
      removeEventListener("keydown", onKey);
      removeEventListener("pointerdown", onDown);
      removeEventListener("scroll", close, { capture: true });
      removeEventListener("resize", close);
    };
  }, [open]);

  const shared = {
    ref: trigger, className, "aria-label": label,
    onPointerEnter: e => { if (e.pointerType === "mouse") later(true, 100); },
    onPointerLeave: e => { if (e.pointerType === "mouse") later(false, 60); },
    onFocus: e => { if (e.target.matches(":focus-visible")) setOpen(true); },
    onBlur: () => setOpen(false),
  };
  const press = e => {
    clearTimeout(timer.current);
    const touch = e.nativeEvent.pointerType === "touch";
    setOpen(o => touch ? !o : true);
  };
  return <>
    {href
      // a link's label already says everything in its pop-up, so screen readers aren't told twice
      ? <a href={href} onClick={onLink} {...shared}>{children}</a>
      : <button type="button" {...shared} aria-describedby={open ? id : undefined} onClick={press}>{children}</button>}
    {open && createPortal(<div className={"hint" + (wide ? " wide" : "")} id={id} role={href ? undefined : "tooltip"} aria-hidden={href ? true : undefined} ref={box}>{tip}</div>, document.body)}
  </>;
}
