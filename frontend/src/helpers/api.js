// fetches JSON from the backend; in development Vite forwards /api to the FastAPI server
export async function getJson(path, signal) {
  const res = await fetch(`/api${path}`, { signal });
  if (!res.ok) throw new Error(`${path} returned ${res.status}`);
  return res.json();
}

// 200000000 -> "€200m", 75500000 -> "€75.5m"
const eur = new Intl.NumberFormat("en-GB", { style: "currency", currency: "EUR", notation: "compact", maximumFractionDigits: 1 });
export const euros = value => eur.format(value).toLowerCase();
