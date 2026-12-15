import { useEffect, useRef, useState } from "react";
import { reducedMotion } from "../../helpers/time.js";

// clips live in public/videos named clip1.mp4, clip2.mp4 ... (up to clip8); missing numbers are skipped
const SOURCES = Array.from({ length: 8 }, (_, i) => `/videos/clip${i + 1}.mp4`);
const FADE = 1.6; // seconds of crossfade, matches the CSS

// two stacked players crossfade from one clip to the next, fixed behind the whole page
export default function BackgroundVideo() {
  const a = useRef(null);
  const b = useRef(null);
  const [hasVideo, setHasVideo] = useState(false);

  // the video darkens as you scroll down to the panels
  useEffect(() => {
    const root = document.documentElement;
    const onScroll = () => root.style.setProperty("--dim", Math.min(scrollY / (innerHeight * 0.4), 1).toFixed(3));
    addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => { removeEventListener("scroll", onScroll); root.style.removeProperty("--dim"); };
  }, []);

  useEffect(() => {
    const players = [a.current, b.current];
    let active = 0, idx = -1, fading = false, stopped = false, fadeTimer;

    // loads the next clip that exists into a player
    const loadNext = (player, tries = 0) => new Promise((ok, fail) => {
      if (stopped || tries >= SOURCES.length) return fail();
      idx = (idx + 1) % SOURCES.length;
      player.onloadeddata = () => { player.onerror = null; ok(); };
      player.onerror = () => loadNext(player, tries + 1).then(ok, fail);
      player.src = SOURCES[idx];
      player.load();
    });

    // starts the waiting player, fades it in and fades the old one out
    const crossfade = () => {
      const cur = players[active], nxt = players[1 - active];
      fading = true;
      nxt.currentTime = 0;
      nxt.play().catch(() => {});
      nxt.classList.add("on");
      cur.classList.remove("on");
      active = 1 - active;
      fadeTimer = setTimeout(() => { cur.pause(); fading = false; loadNext(cur).catch(() => {}); }, FADE * 1000);
    };

    const onTime = e => {
      const p = e.target;
      if (p === players[active] && !fading && p.duration && p.duration - p.currentTime <= FADE && players[1 - active].readyState >= 2) crossfade();
    };
    const onEnded = e => { if (e.target === players[active] && !fading) crossfade(); };
    players.forEach(p => { p.addEventListener("timeupdate", onTime); p.addEventListener("ended", onEnded); });

    loadNext(players[0]).then(() => {
      if (stopped) return;
      setHasVideo(true);
      players[0].classList.add("on");
      // with reduced motion the first frame stays as a still image
      if (!reducedMotion()) { players[0].play().catch(() => {}); loadNext(players[1]).catch(() => {}); }
    }).catch(() => {});

    return () => {
      stopped = true;
      clearTimeout(fadeTimer);
      players.forEach(p => {
        p.removeEventListener("timeupdate", onTime);
        p.removeEventListener("ended", onEnded);
        p.onloadeddata = p.onerror = null;
        p.pause();
        p.removeAttribute("src");
        p.classList.remove("on");
      });
    };
  }, []);

  return (
    <div className={`backdrop${hasVideo ? " has-video" : ""}`} aria-hidden="true">
      <div className="footage" />
      <video ref={a} className="clip" muted playsInline preload="auto" />
      <video ref={b} className="clip" muted playsInline preload="auto" />
      <div className="shade" />
      <div className="dim" />
    </div>
  );
}
