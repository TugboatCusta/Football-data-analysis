// fetches JSON from the backend; in development Vite forwards /api to the FastAPI server
export async function getJson(path, signal) {
  const res = await fetch(`/api${path}`, { signal });
  if (!res.ok) throw new Error(`${path} returned ${res.status}`);
  return res.json();
}

// 200000000 -> "€200m", 75500000 -> "€75.5m"
export const euros = value => `€${+(value / 1e6).toFixed(1)}m`;
