// Allocate the remaining display units to the largest fractions. The API has
// already rounded each probability, so normalise before rounding for display.
export function percentages({ home_win, draw, away_win }, decimals = 0) {
  const scale = 10 ** decimals;
  const sum = home_win + draw + away_win;
  const exact = [home_win, draw, away_win].map(p => p * 100 * scale / sum);
  const units = exact.map(Math.floor);
  const remaining = 100 * scale - units.reduce((a, b) => a + b);
  const fraction = i => exact[i] - units[i];
  const order = [0, 1, 2].sort((a, b) => fraction(b) - fraction(a));
  for (const i of order.slice(0, remaining)) units[i]++;
  return units.map(n => n / scale);
}
