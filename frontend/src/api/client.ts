// Talks to the Python app that serves these screens (same origin, same PIN session as the old pages).

export class Locked extends Error {}

export async function getJSON<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== '') qs.set(k, String(v));
  }
  const url = `/api/v1${path}${qs.toString() ? `?${qs}` : ''}`;
  const res = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
  if (res.status === 401) {
    // Session ended (idle lock): unlock with the PIN and come back here.
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
    throw new Locked('locked');
  }
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return (await res.json()) as T;
}
