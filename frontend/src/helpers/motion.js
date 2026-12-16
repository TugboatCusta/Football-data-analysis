// shared easing, matches --ease-out and --ease-in-out in index.css
export const EASE_OUT = "cubic-bezier(.23,1,.32,1)";
export const EASE_IN_OUT = "cubic-bezier(.77,0,.175,1)";

export const reducedMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// shortcut hint for the search: ⌘ K on Apple devices, Ctrl K elsewhere
export const searchKey = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ K" : "Ctrl K";
