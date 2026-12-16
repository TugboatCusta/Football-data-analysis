import { useLayoutEffect, useRef } from "react";

// clips a highlight layer to the pressed button inside box, so the highlight slides from option to option;
// returns the refs for the box and the layer
export function useSlideTo(active, inset = 0, round = 999) {
  const box = useRef(null), layer = useRef(null);
  useLayoutEffect(() => {
    const measure = () => {
      const el = box.current?.querySelector("[aria-pressed=true]");
      if (!el || !layer.current) return;
      const right = box.current.scrollWidth - el.offsetLeft - el.offsetWidth;
      layer.current.style.width = `${box.current.scrollWidth}px`;
      layer.current.style.clipPath = `inset(0 ${right + inset}px 0 ${el.offsetLeft + inset}px round ${round}px)`;
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(box.current);
    return () => ro.disconnect();
  }, [active, inset, round]);
  return [box, layer];
}
