import { allClubs } from "../data/clubs.js";

// two clubs' colours for charts that set one side against the other (so neither reads as "good" the way green would).
// Held to the dataviz checks for the dark surface: OKLCH lightness 0.48-0.70, chroma >= 0.10, and the pair
// apart by OKLab ΔE >= 15 for normal vision and >= 8 under protan and deutan colour blindness.

const s2lin = c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const lin2s = c => { c = Math.max(0, Math.min(1, c)); return c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055; };
const toLin = hex => { const h = hex.replace("#", ""), f = h.length === 3 ? h.replace(/./g, c => c + c) : h; return [0, 2, 4].map(i => s2lin(parseInt(f.slice(i, i + 2), 16) / 255)); };
const toHex = lin => "#" + lin.map(c => Math.round(lin2s(c) * 255).toString(16).padStart(2, "0")).join("");

function labFromLin([r, g, b]) {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s, 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s, 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s];
}
function linFromLab([L, a, b]) {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s];
}
const inGamut = lin => lin.every(c => c >= -1e-4 && c <= 1 + 1e-4);

// colour-blindness simulation (Machado 2009), as in the dataviz validator
const MACHADO = {
  protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
};
const sim = (lin, M) => M.map(row => Math.max(0, Math.min(1, row[0] * lin[0] + row[1] * lin[1] + row[2] * lin[2])));
const dE = (x, y) => { const a = labFromLin(x), b = labFromLin(y); return 100 * Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]); };
const apart = (h1, h2) => {
  const [x, y] = [toLin(h1), toLin(h2)];
  return dE(x, y) >= 15 && Math.min(dE(sim(x, MACHADO.protan), sim(y, MACHADO.protan)), dE(sim(x, MACHADO.deutan), sim(y, MACHADO.deutan))) >= 8;
};

// a club colour moved into the dark-surface band, keeping its hue; null for whites, blacks and greys
function chartable(hex) {
  const [L, a, b] = labFromLin(toLin(hex));
  const C = Math.hypot(a, b), hue = Math.atan2(b, a);
  if (C < 0.04) return null;
  for (const l of [Math.min(Math.max(L, 0.54), 0.66), 0.6, 0.56, 0.64]) {
    // largest chroma (from the club's own, at least 0.12) that still fits in sRGB
    for (let c = Math.max(C, 0.12); c >= 0.1; c -= 0.005) {
      const lin = linFromLab([l, c * Math.cos(hue), c * Math.sin(hue)]);
      if (inGamut(lin)) return toHex(lin);
    }
  }
  return null;
}

// the reference palette's dark steps, for clubs with no usable colour or a clash
const FALLBACK = ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"];
const options = team => [...(allClubs[team] ? [chartable(allClubs[team][1]), chartable(allClubs[team][2])] : []), ...FALLBACK].filter(Boolean);

export function pairColours(home, away) {
  const h = options(home)[0];
  const a = options(away).find(c => apart(h, c));
  return [h, a];
}

// text on a club colour: the club's second colour when it reads at WCAG AA (4.5:1), else white or near-black
const luminance = hex => { const [r, g, b] = toLin(hex); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
export function readableInk(bg, fg) {
  if (fg && contrast(bg, fg) >= 4.5) return fg;
  return contrast(bg, "#ffffff") >= contrast(bg, "#0b0c0e") ? "#ffffff" : "#0b0c0e";
}
