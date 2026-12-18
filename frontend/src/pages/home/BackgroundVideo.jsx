import { useEffect, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";

const SOURCES = ["/videos/clip1.mp4", "/videos/clip2.mp4", "/videos/clip3.mp4"];
const FADE = 1.6; // seconds of crossfade, matches the CSS
const AHEAD = 4;  // allow time to buffer before the crossfade

// two stacked players crossfade from one clip to the next, fixed behind the whole page
export default function BackgroundVideo() {
  const dim = useRef(null);
  const a = useRef(null);
  const b = useRef(null);
  const [paused, setPaused] = useState(() => !!navigator.connection?.saveData);
  const pausedRef = useRef(paused);
  const refresh = useRef(null);

  useEffect(() => {
    const players = [a.current, b.current];
    let active = 0, idx = -1, fading = false, queued = false, stopped = false, fadeTimer;
    let hidden = false, started = false, requested = false;

    // loads the next clip that exists into a player
    const loadNext = (player, tries = 0) => new Promise((ok, fail) => {
      if (stopped || tries >= SOURCES.length) return fail();
      idx = (idx + 1) % SOURCES.length;
      player.onloadeddata = () => { player.onerror = null; ok(); };
      player.onerror = () => loadNext(player, tries + 1).then(ok, fail);
      player.preload = "auto";
      player.src = SOURCES[idx];
      player.load();
    });

    // Leave both players without a source until motion is allowed and visible.
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const isStill = () => stopped || hidden || document.hidden || motion.matches || pausedRef.current;
    const sync = () => {
      if (stopped) return;
      const still = isStill();
      if (!still && !requested) {
        requested = true;
        loadNext(players[0]).then(() => {
          if (stopped) return;
          started = true;
          sync();
        }).catch(() => {});
        return;
      }
      if (!started) return;
      if (still) players.forEach(p => p.pause());
      else if (players[active].ended && players[1-active].readyState >= 2) crossfade();
      else {
        const current = players[active];
        current.play().then(() => {
          if (!isStill() && current === players[active]) current.classList.add("on");
        }).catch(() => {});
      }
    };

    // starts the waiting player, fades it in and fades the old one out
    const crossfade = () => {
      if (isStill() || fading) return;
      const cur = players[active], nxt = players[1 - active];
      fading = true;
      nxt.currentTime = 0;
      nxt.play().catch(() => {});
      nxt.classList.add("on");
      cur.classList.remove("on");
      active = 1 - active;
      fadeTimer = setTimeout(() => { cur.pause(); fading = false; queued = false; }, FADE * 1000);
    };

    const onTime = e => {
      const p = e.target;
      if (isStill() || p !== players[active] || fading || !p.duration) return;
      const left = p.duration - p.currentTime;
      // fetch the next clip shortly before it's needed, not at page load
      if (!queued && left <= AHEAD) { queued = true; loadNext(players[1 - active]).then(() => { if (players[active].ended && !fading) crossfade(); }, () => {}); }
      if (left <= FADE && players[1 - active].readyState >= 2) crossfade();
    };
    const onEnded = e => { if (e.target === players[active] && !fading && players[1 - active].readyState >= 2) crossfade(); };
    players.forEach(p => { p.addEventListener("timeupdate", onTime); p.addEventListener("ended", onEnded); });

    // the video darkens as you scroll down to the panels; once the dim is at full strength it's barely
    // visible, so it pauses to save CPU and battery, and resumes from the same frame on the way back up
    const onScroll = () => {
      const d = Math.min(scrollY / (innerHeight * 0.4), 1);
      dim.current.style.opacity = d.toFixed(3);
      if ((d >= 1) !== hidden) { hidden = d >= 1; sync(); }
    };
    addEventListener("scroll", onScroll, { passive: true });
    refresh.current = sync;
    document.addEventListener("visibilitychange", sync);
    motion.addEventListener("change", sync);
    onScroll();
    sync();

    return () => {
      stopped = true;
      refresh.current = null;
      document.removeEventListener("visibilitychange", sync);
      motion.removeEventListener("change", sync);
      clearTimeout(fadeTimer);
      removeEventListener("scroll", onScroll);
      players.forEach(p => {
        p.removeEventListener("timeupdate", onTime);
        p.removeEventListener("ended", onEnded);
        p.onloadeddata = p.onerror = null;
        p.pause();
        p.removeAttribute("src");
        p.load();
        p.classList.remove("on");
      });
    };
  }, []);

  return (
    <>
    <div className="backdrop" aria-hidden="true">
      <div className="footage" />
      <video ref={a} className="clip" muted playsInline preload="none" />
      <video ref={b} className="clip" muted playsInline preload="none" />
      <div className="shade" />
      <div className="dim" ref={dim} />
    </div>
    <button className="background-toggle" aria-label={paused ? "Play background" : "Pause background"}
      onClick={() => {
        pausedRef.current = !paused;
        setPaused(!paused);
        refresh.current?.();
      }}>
      {paused ? <Play size={16} aria-hidden="true" /> : <Pause size={16} aria-hidden="true" />}
    </button>
    </>
  );
}
