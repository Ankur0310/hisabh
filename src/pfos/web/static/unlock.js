// Unlock with a fingerprint (D91). Phone: Android's own sheet (the form posts, the app asks for the touch).
// Laptop: Touch ID / Windows Hello through a passkey for "localhost"; its PRF secret unlocks the kept PIN.
(function () {
  const finger = document.getElementById('finger-form');
  if (finger && finger.dataset.auto === '1') finger.requestSubmit(); // ask by itself; after a cancel the page shows why, and waits

  const box = document.getElementById('touch');
  if (!box) return;
  const go = document.getElementById('touch-go');
  const err = document.getElementById('touch-error');
  const say = (m) => {
    err.textContent = m;
    err.hidden = false;
  };
  const b64u = (s) => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), (c) => c.charCodeAt(0));
  const enc = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');

  if (location.hostname !== 'localhost') {
    // passkeys belong to a name, not a number: the same app at localhost
    go.textContent = 'Unlock with fingerprint (opens at localhost)';
    go.addEventListener('click', () => {
      location.href = `${location.protocol}//localhost:${location.port}/login?next=${encodeURIComponent(box.dataset.next)}`;
    });
    return;
  }
  if (!window.PublicKeyCredential) {
    go.disabled = true;
    say("This browser can't use the fingerprint. Use your PIN.");
    return;
  }
  go.addEventListener('click', async () => {
    err.hidden = true;
    go.disabled = true;
    try {
      const o = await (await fetch('/login/touch/options')).json();
      const evalByCredential = {};
      o.keys.forEach((k) => (evalByCredential[k.id] = { first: b64u(k.salt) }));
      const cred = await navigator.credentials.get({
        publicKey: {
          challenge: b64u(o.challenge),
          rpId: o.rp,
          allowCredentials: o.keys.map((k) => ({ type: 'public-key', id: b64u(k.id) })),
          userVerification: 'required',
          extensions: { prf: { evalByCredential } },
        },
      });
      const first = cred.getClientExtensionResults().prf?.results?.first;
      if (!first) throw new Error("This browser didn't give back the fingerprint's secret. Use your PIN.");
      const r = await fetch('/login/touch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: enc(cred.rawId), prf: enc(first), next: box.dataset.next }),
      });
      const out = await r.json();
      if (!r.ok) throw new Error(out.error || 'That fingerprint didn’t unlock hisabh.');
      location.href = out.go;
    } catch (e) {
      say(e.name === 'NotAllowedError' ? 'Cancelled. Use your fingerprint again or your PIN.' : e.message);
      go.disabled = false;
    }
  });
})();
