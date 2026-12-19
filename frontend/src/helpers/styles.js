import { useEffect, useState } from "react";
import { getJson } from "./api.js";

// Every club's style tags and numbers, from /styles. Several parts of a page use it, so it's fetched once and kept for
// an hour. null means it isn't here yet or couldn't load; pages then simply leave the tags out.
const KEEP = 60 * 60 * 1000;
let saved = null, savedAt = 0, request = null;

export function loadStyles() {
  if (saved && Date.now() - savedAt < KEEP) return Promise.resolve(saved);
  return request ??= getJson("/styles").then(data => {
    savedAt = Date.now();
    return saved = data;
  }).catch(() => saved).finally(() => { request = null; });
}

export default function useStyles() {
  const [styles, set] = useState(saved);
  useEffect(() => {
    let live = true;
    loadStyles().then(data => { if (live) set(data); });
    return () => { live = false; };
  }, []);
  return styles;
}

// the order tags and rows appear in; Crosses is an extra for the team page only
export const TAGS = ["Possession", "Direct", "Short", "Mixed"];
export const LABELS = { Possession: "Possession-based", Direct: "Direct", Short: "Short", Mixed: "Balanced", Crosses: "Crosses a lot" };

// the plain-English rule behind each tag
export const RULES = {
  Possession: "Keeps the ball. Among the clubs with the most possession.",
  Direct: "Gets the ball forward with long passes. Among the clubs that go long most often.",
  Short: "Builds with short passes. Among the clubs that go long least often.",
  Crosses: "Among the clubs that cross most often, for the passes they make.",
  Mixed: "No strong lean towards possession, long passes or short passes.",
};

const ordinal = n => n + (n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th");
// counts from the nearer end, so nobody is "20th highest"; mid-table ranks say little
export const placeText = (n, clubs = 20) => {
  if (Math.abs(n - (clubs + 1) / 2) < 2) return "around the middle";
  const [k, word] = n <= clubs / 2 ? [n, "highest"] : [clubs + 1 - n, "lowest"];
  return k === 1 ? word : `${ordinal(k)} ${word}`;
};
export const cap = s => s[0].toUpperCase() + s.slice(1);
