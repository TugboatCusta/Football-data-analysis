// Matches --ease-out in index.css.
export const EASE_OUT = "cubic-bezier(.23,1,.32,1)";

const preference = matchMedia("(prefers-reduced-motion: reduce)");
export const skipMotion = () => preference.matches || document.documentElement.hasAttribute("data-keyboard");

// Capture input before a click or arrow key changes the view. Keep this outside
// React so switching input devices doesn't re-render the page.
export function trackMotionInput() {
  const root = document.documentElement;
  function finishTransitions() {
    for (const animation of document.querySelector("main")?.getAnimations({ subtree: true }) ?? []) {
      // Only finish scripted UI transitions. CSS handles its own preferences.
      if (animation.constructor === Animation && animation.playState === "running" &&
          Number.isFinite(animation.effect?.getComputedTiming().endTime)) {
        animation.finish();
      }
    }
  }
  function keyboard(event) {
    if (["Shift", "Control", "Alt", "Meta"].includes(event.key) || root.hasAttribute("data-keyboard")) return;
    root.setAttribute("data-keyboard", "");
    finishTransitions();
  }
  const pointer = () => root.removeAttribute("data-keyboard");
  const changed = () => { if (preference.matches) finishTransitions(); };
  document.addEventListener("keydown", keyboard, true);
  document.addEventListener("pointerdown", pointer, true);
  preference.addEventListener("change", changed);
  return () => {
    document.removeEventListener("keydown", keyboard, true);
    document.removeEventListener("pointerdown", pointer, true);
    preference.removeEventListener("change", changed);
  };
}

// shortcut hint for the search: ⌘ K on Apple devices, Ctrl K elsewhere
export const searchKey = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ K" : "Ctrl K";
