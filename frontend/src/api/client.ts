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

/** Post a form to the Python app the way the old pages did; returns the message it shows next (msg=…). */
export async function postForm(action: string, fields: [string, string][]): Promise<string> {
  const body = new URLSearchParams();
  for (const [k, v] of fields) body.append(k, v);
  const res = await fetch(action, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  });
  if (res.redirected && new URL(res.url).pathname === '/login') {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
    throw new Locked('locked');
  }
  if (!res.ok) throw new Error(`${res.status}`);
  const u = new URL(res.url);
  return u.searchParams.get('msg') ?? u.searchParams.get('error') ?? '';
}

/** JSON in, JSON out, for the new /api/v1 actions. */
export async function sendJSON<T>(method: 'POST' | 'PUT' | 'DELETE', path: string, data?: unknown): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    method,
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (res.status === 401) {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
    throw new Locked('locked');
  }
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((out as { detail?: string }).detail ?? `${res.status}`);
  return out as T;
}

/** Upload one file (multipart) to an /api/v1 action; JSON back. */
export async function sendFile<T>(path: string, file: File, field = 'file'): Promise<T> {
  const body = new FormData();
  body.append(field, file);
  const res = await fetch(`/api/v1${path}`, { method: 'POST', credentials: 'same-origin', body });
  if (res.status === 401) {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
    throw new Locked('locked');
  }
  const out = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error((out as { detail?: string }).detail ?? `${res.status}`);
  return out as T;
}
