// Heatmaps arrive as one pitch cell number per action: 24 columns by 16 rows, counted left to right from the top,
// with the team always attacking to the right (src/players/Load_heatmaps.py).
export const COLS = 24;
export const ROWS = 16;

export function countCells(cells) {
  const counts = Array(COLS * ROWS).fill(0);
  for (const c of cells) counts[c]++;
  return counts;
}

// share of actions in the team's own, middle and attacking third, as whole numbers that add up to 100
export function thirds(cells) {
  if (!cells.length) return [0, 0, 0];
  const exact = [0, 0, 0];
  for (const c of cells) exact[Math.floor((c % COLS) / (COLS / 3))] += 100 / cells.length;
  const out = exact.map(n => Math.floor(n + 1e-9));
  const order = [0, 1, 2].sort((a, b) => (exact[b] - out[b]) - (exact[a] - out[a]));
  for (let i = 0, left = 100 - out[0] - out[1] - out[2]; i < left; i++) out[order[i]]++;
  return out;
}

// how much each cell counts towards each pixel along one side of the pitch; dividing by the sum keeps the edges from fading
function weights(pixels, cells) {
  return Array.from({ length: pixels }, (_, i) => {
    const at = (i + .5) / pixels * cells;
    const w = Array.from({ length: cells }, (_, k) => Math.exp(-((at - k - .5) ** 2) / 2.6));
    const sum = w.reduce((a, b) => a + b);
    return w.map(n => n / sum);
  });
}

// the counts blurred into a smooth surface of width x height values, from 0 to 1
export function smooth(counts, width, height) {
  const across = weights(width, COLS), down = weights(height, ROWS);
  const rows = Array.from({ length: ROWS }, (_, r) => across.map(w => w.reduce((s, n, c) => s + n * counts[r * COLS + c], 0)));
  const out = new Float32Array(width * height);
  let top = 0;
  for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) {
    let v = 0;
    for (let r = 0; r < ROWS; r++) v += down[y][r] * rows[r][x];
    out[y * width + x] = v;
    if (v > top) top = v;
  }
  return top ? out.map(v => v / top) : out;
}

// one hue from the pitch's green to pale yellow, always getting lighter, so more actions look brighter to everyone
const STOPS = [[0, [18, 54, 42]], [.25, [52, 74, 34]], [.5, [160, 104, 14]], [.75, [245, 166, 35]], [1, [255, 240, 190]]];
export const SCALE = `linear-gradient(90deg,${STOPS.map(([at, rgb]) => `rgb(${rgb}) ${at * 100}%`).join()})`;

export function colour(v) {
  const n = Math.max(0, Math.min(1, v));
  const i = Math.max(1, STOPS.findIndex(([at]) => at >= n));
  const [from, a] = STOPS[i - 1], [to, b] = STOPS[i];
  return a.map((c, k) => Math.round(c + (b[k] - c) * (n - from) / (to - from)));
}
