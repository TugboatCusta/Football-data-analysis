// fetches JSON from the backend; in development Vite forwards /api to the FastAPI server
export async function getJson(path, signal) {
  const res = await fetch(`/api${path}`, { signal });
  if (!res.ok) throw new Error(`${path} returned ${res.status}`);
  return res.json();
}

// 200000000 -> "€200m", 75500000 -> "€75.5m"
const eur = new Intl.NumberFormat("en-GB", { style: "currency", currency: "EUR", notation: "compact", maximumFractionDigits: 1 });
export const euros = value => eur.format(value).toLowerCase();

// model estimates are typically ~8% off, so show them no finer than that: €205m, not €205.4m
export const roundEstimate = value => (value >= 1e7 ? Math.round(value / 1e6) * 1e6 : Math.round(value / 1e5) * 1e5);
export const estimate = value => euros(roundEstimate(value));

// a labelled player whose next-price forecast points the other way from his label
export const mixedSignal = v => v.forecast_eur != null && v.price_eur != null && (
  (v.performance_label === "above" && v.forecast_eur < v.price_eur) ||
  (v.performance_label === "below" && v.forecast_eur > v.price_eur));
