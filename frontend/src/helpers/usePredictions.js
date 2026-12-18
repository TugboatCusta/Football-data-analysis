import { useEffect, useRef, useState } from "react";
import { getJson } from "./api.js";

// An absent round is loading, null means the request failed, and an empty
// predictions list means the request succeeded but no forecasts were published.
export default function usePredictions(rounds) {
  const [cache, setCache] = useState({});
  const pending = useRef(new Map());
  const visible = [...new Set(rounds.map(String))];
  const missing = visible.filter(n => !(n in cache)).join(",");
  useEffect(() => {
    const requests = pending.current;
    return () => {
      for (const controller of requests.values()) controller.abort();
      requests.clear();
    };
  }, []);

  // A slow prefetch must not delay the current week or another team's results.
  useEffect(() => {
    const needed = new Set(missing ? missing.split(",") : []);
    for (const [n, controller] of pending.current) {
      if (needed.has(n)) continue;
      controller.abort();
      pending.current.delete(n);
    }
    for (const n of needed) {
      if (pending.current.has(n)) continue;
      const controller = new AbortController();
      pending.current.set(n, controller);
      getJson("/predictions?gameweek=" + n, controller.signal).catch(() => null).then(data => {
        if (controller.signal.aborted) return;
        // Keep the round registered until React commits its cache update.
        setCache(prev => ({ ...prev, [n]: Array.isArray(data?.predictions) ? data : null }));
      });
    }
  }, [missing]);

  const failed = visible.filter(n => cache[n] === null);
  function retry() {
    setCache(prev => {
      const next = { ...prev };
      for (const n of failed) delete next[n];
      return next;
    });
  }
  return { cache, failed, retry };
}
