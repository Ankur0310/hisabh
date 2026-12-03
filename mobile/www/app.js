/* hisabh phone app: a read-only copy of your money, synced from your laptop over home Wi-Fi.
   Everything stays on this phone: the copy is stored encrypted, opened with the key from the pairing QR code,
   and the app is locked with your PIN. No server, no account, no internet needed. */
(function () {
  'use strict';

  const K = { pin: 'hb.pin', pair: 'hb.pair', box: 'hb.box', synced: 'hb.synced', show: 'hb.show' };
  const AAD = new TextEncoder().encode('hisabh-phone-v1');
  const LOCK_AFTER_MS = 60 * 1000;
  const PAGE = 50;
  const app = document.getElementById('app');
  const st = { unlocked: false, data: null, tab: 'today', sub: null, month: 0, filter: '', shown: PAGE,
               sync: { state: 'idle', msg: '' }, hiddenAt: 0, pinTry: '', pinFirst: '', pairErr: '' };

  // ------------------------------------------------------------------ small helpers
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const store = {
    get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage full or blocked */ } },
    del: k => { try { localStorage.removeItem(k); } catch (e) { /* ignore */ } },
  };
  const showMode = () => store.get(K.show) === '1';
  const nf = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  function inr(paise, opts) {
    if (showMode() && !(opts && opts.always)) return '₹ ••••';
    const v = Math.round((paise || 0) / 100);
    return (v < 0 ? '−₹' : '₹') + nf.format(Math.abs(v));
  }
  function money(minor, cur) {
    if (!cur || cur === 'INR') return inr(minor);
    if (showMode()) return cur + ' ••••';
    return cur + ' ' + (minor / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 });
  }
  function who(name, i) { return showMode() ? 'Friend ' + String.fromCharCode(65 + (i % 26)) : name; }
  function day(iso, withYear) {
    if (!iso) return '';
    const d = new Date(String(iso).slice(0, 10) + 'T00:00:00');
    return d.toLocaleDateString('en-IN', withYear ? { day: 'numeric', month: 'short', year: 'numeric' } : { day: 'numeric', month: 'short' });
  }
  function when(iso) {
    if (!iso) return 'never';
    const d = new Date(iso);
    return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) + ', ' + d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
  }
  const icons = {
    today: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg>',
    money: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M16 15h2"/></svg>',
    people: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><circle cx="17" cy="9" r="2.6"/><path d="M16.5 14.2c2.6.2 4.4 2 5 4.8"/></svg>',
    invest: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 20h18M5 16l4.5-5 3.5 3 6-7"/><path d="M15 7h4v4"/></svg>',
    more: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><circle cx="5" cy="12" r="1.6"/><circle cx="12" cy="12" r="1.6"/><circle cx="19" cy="12" r="1.6"/></svg>',
    eye: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>',
    eyeOff: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M3 3l18 18M10.6 5.1A10.6 10.6 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.1M6.6 6.6C3.7 8.5 2 12 2 12s3.6 7 10 7c1.7 0 3.2-.5 4.5-1.2"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>',
  };
  const seriesColour = i => 'var(--s' + ((i % 7) + 1) + ')';

  // ------------------------------------------------------------------ Capacitor (when running as the Android app)
  // capacitor.js (Capacitor's runtime) gives registerPlugin; without it there is no way to reach the scanner or the
  // back button, so the app checks for it and falls back to pasting the pairing text.
  const core = window.capacitorExports || {};
  const Cap = core.Capacitor || window.Capacitor;
  const native = !!(Cap && Cap.isNativePlatform && Cap.isNativePlatform());
  const plugin = name => {
    const reg = core.registerPlugin || (Cap && Cap.registerPlugin);
    return native && reg ? reg(name) : null;
  };

  // ------------------------------------------------------------------ crypto: PIN and the copy's key
  async function sha256(text) {
    const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return Array.from(new Uint8Array(buf)).map(b => b.toString(16).padStart(2, '0')).join('');
  }
  function b64(s, url) {
    if (url) { s = s.replace(/-/g, '+').replace(/_/g, '/'); while (s.length % 4) s += '='; }
    const bin = atob(s); const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }
  async function openBox(box, keyB64) {
    const key = await crypto.subtle.importKey('raw', b64(keyB64, true), 'AES-GCM', false, ['decrypt']);
    const plain = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b64(box.n), additionalData: AAD }, key, b64(box.c));
    const stream = new Blob([plain]).stream().pipeThrough(new DecompressionStream('gzip'));
    return JSON.parse(await new Response(stream).text());
  }

  // ------------------------------------------------------------------ sync over home Wi-Fi
  function pairing() { try { return JSON.parse(store.get(K.pair) || 'null'); } catch (e) { return null; } }
  async function fetchWithTimeout(url, opts, ms) {
    const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), ms);
    try { return await fetch(url, Object.assign({}, opts, { signal: ctl.signal })); } finally { clearTimeout(t); }
  }
  async function sync(manual) {
    const p = pairing();
    if (!p || st.sync.state === 'busy') return;
    st.sync = { state: 'busy', msg: 'Looking for your laptop…' }; renderSyncLine();
    let lastErr = '';
    for (const host of p.hosts || []) {
      const base = /^https?:\/\//.test(host) ? host : 'http://' + host + ':' + p.port;
      try {
        const r = await fetchWithTimeout(base + '/hisabh/snapshot', { headers: { 'X-Hisabh-Device': p.id, 'Authorization': 'Bearer ' + p.t } }, 6000);
        if (r.status === 401) { st.sync = { state: 'removed', msg: 'This phone was removed on the laptop. Pair it again from More.' }; return render(); }
        if (r.status === 429) { lastErr = 'Too many tries. Wait a few minutes.'; continue; }
        if (!r.ok) { lastErr = 'The laptop said ' + r.status + '.'; continue; }
        const box = await r.json();
        st.data = await openBox(box, p.k);
        store.set(K.box, JSON.stringify(box)); store.set(K.synced, new Date().toISOString());
        if (host !== (p.hosts || [])[0]) { p.hosts = [host].concat(p.hosts.filter(h => h !== host)); store.set(K.pair, JSON.stringify(p)); }
        st.sync = { state: 'ok', msg: '' };
        return render();
      } catch (e) { lastErr = e && e.name === 'AbortError' ? '' : String(e && e.message || e); }
    }
    st.sync = { state: 'away', msg: manual && lastErr ? lastErr : '' };
    render();
  }
  async function loadCopy() {
    const p = pairing(); const raw = store.get(K.box);
    if (!p || !raw) return;
    try { st.data = await openBox(JSON.parse(raw), p.k); } catch (e) { st.data = null; }
  }

  // ------------------------------------------------------------------ lock screen
  function renderLock() {
    const saved = store.get(K.pin);
    const setting = !saved;
    const title = setting ? (st.pinFirst ? 'Type the same PIN again' : 'Choose a 4-digit PIN for this app') : 'Enter your PIN';
    app.innerHTML = `
      <section class="gate">
        <div class="brand">hisabh</div>
        <p class="muted" style="margin:0">${esc(title)}</p>
        <div class="dots" aria-label="${st.pinTry.length} of 4 digits">${[0, 1, 2, 3].map(i => `<span class="${i < st.pinTry.length ? 'on' : ''}"></span>`).join('')}</div>
        <p class="err" id="pin-err" style="min-height:1.2em;margin:0"></p>
        <div class="keypad">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => `<button data-k="${n}">${n}</button>`).join('')}
          <button class="ghost" data-k="clear">Clear</button><button data-k="0">0</button><button class="ghost" data-k="del" aria-label="Delete">⌫</button></div>
        ${setting ? '<p class="muted small" style="max-width:32ch">This PIN only opens the app on this phone. It is different from the laptop PIN if you like.</p>' : ''}
      </section>`;
    app.querySelectorAll('[data-k]').forEach(b => b.addEventListener('click', () => pinKey(b.dataset.k)));
  }
  async function pinKey(k) {
    if (k === 'clear') st.pinTry = '';
    else if (k === 'del') st.pinTry = st.pinTry.slice(0, -1);
    else if (st.pinTry.length < 4) st.pinTry += k;
    if (st.pinTry.length < 4) return renderLock();
    const pin = st.pinTry; st.pinTry = '';
    const saved = store.get(K.pin);
    if (!saved) {
      if (!st.pinFirst) { st.pinFirst = pin; return renderLock(); }
      if (st.pinFirst !== pin) { st.pinFirst = ''; renderLock(); return say('The two PINs were different. Choose again.'); }
      const salt = Array.from(crypto.getRandomValues(new Uint8Array(8))).map(b => b.toString(16).padStart(2, '0')).join('');
      store.set(K.pin, salt + ':' + await sha256(salt + pin)); st.pinFirst = '';
      return unlocked();
    }
    const [salt, hash] = saved.split(':');
    if (await sha256(salt + pin) === hash) return unlocked();
    renderLock(); say('Wrong PIN.');
    function say(m) { const e = document.getElementById('pin-err'); if (e) e.textContent = m; }
  }
  async function unlocked() {
    st.unlocked = true;
    if (!st.data) await loadCopy();
    render();
    if (pairing()) sync(false);
  }

  // ------------------------------------------------------------------ pairing
  function renderPair() {
    const scanner = plugin('CapacitorBarcodeScanner');
    app.innerHTML = `
      <section class="gate">
        <div class="brand">hisabh</div>
        <p style="margin:0;max-width:34ch">Pair with your laptop once. After that, this phone updates itself whenever it is on the same Wi-Fi.</p>
        <ol class="small muted" style="text-align:left;max-width:34ch;margin:0;padding-left:1.2em">
          <li>On the laptop, open hisabh → Settings → Phone, and turn phone sync on.</li>
          <li>Press “Pair a phone”: a QR code appears.</li>
          <li>Scan it here. Keep the phone on the same Wi-Fi.</li>
        </ol>
        <div class="stack">
          ${scanner ? '<button class="primary" id="scan">Scan the QR code</button>' : ''}
          <details ${scanner ? '' : 'open'}><summary class="small">${scanner ? "Can't scan? Paste the pairing text" : 'Paste the pairing text from the laptop'}</summary>
            <p class="tiny muted" style="text-align:left">On the laptop, open “Can't scan? Copy the pairing text”. Or point Google Lens at the QR code and copy the text it shows.</p>
            <textarea class="paste" id="paste" placeholder='{"v":1,"app":"hisabh",…}'></textarea>
            <button class="secondary" id="use" style="width:100%;margin-top:8px">Pair</button>
          </details>
          <p class="err" style="margin:0">${esc(st.pairErr)}</p>
          ${st.data ? '<button class="secondary" id="cancel">Back</button>' : ''}
        </div>
      </section>`;
    const go = text => pairWith(text);
    const scan = document.getElementById('scan');
    if (scan) scan.addEventListener('click', async () => {
      try {
        const r = await scanner.scanBarcode({ hint: 0, scanInstructions: 'Point at the QR code on your laptop', scanButton: false, android: { scanningLibrary: 'zxing' } });
        go((r && (r.ScanResult || r.scanResult)) || '');
      } catch (e) { st.pairErr = 'Scanning was cancelled. You can paste the pairing text instead.'; renderPair(); }
    });
    document.getElementById('use').addEventListener('click', () => go(document.getElementById('paste').value));
    const c = document.getElementById('cancel'); if (c) c.addEventListener('click', () => { st.sub = null; render(); });
  }
  async function pairWith(text) {
    let p;
    try { p = JSON.parse(String(text).trim()); } catch (e) { p = null; }
    if (!p || p.app !== 'hisabh' || !p.id || !p.t || !p.k || !p.port || !Array.isArray(p.hosts)) {
      st.pairErr = "That isn't a hisabh pairing code. Press “Pair a phone” on the laptop and try again."; return renderPair();
    }
    if (!p.hosts.length) { st.pairErr = "The laptop doesn't seem to be on a Wi-Fi network. Connect it and pair again."; return renderPair(); }
    store.set(K.pair, JSON.stringify(p)); store.del(K.box); st.data = null; st.pairErr = ''; st.sub = null;
    app.innerHTML = '<section class="gate"><div class="brand">hisabh</div><p>Paired. Getting your copy from the laptop…</p></section>';
    await sync(true);
    if (!st.data) { st.pairErr = 'Paired, but the laptop did not answer. Check both are on the same Wi-Fi and that hisabh is open on the laptop, then tap Sync now.'; }
    render();
  }

  // ------------------------------------------------------------------ frame
  const TABS = [['today', 'Today'], ['money', 'Money'], ['people', 'People'], ['invest', 'Invest'], ['more', 'More']];
  const TITLES = { today: 'Today', money: 'Money', people: 'People', invest: 'Investments', more: 'More' };
  function render() {
    if (!st.unlocked) return renderLock();
    if (!pairing() || st.sub === 'pair') return renderPair();
    if (!st.data) {
      app.innerHTML = `<section class="gate"><div class="brand">hisabh</div>
        <p style="max-width:34ch">${st.sync.state === 'busy' ? 'Getting your copy from the laptop…' : 'No copy on this phone yet. Open hisabh on the laptop, keep both on the same Wi-Fi, and sync.'}</p>
        ${st.pairErr ? `<p class="note">${esc(st.pairErr)}</p>` : ''}
        <div class="stack"><button class="primary" id="sync-now">Sync now</button><button class="secondary" id="repair">Pair again</button></div></section>`;
      document.getElementById('sync-now').addEventListener('click', () => sync(true));
      document.getElementById('repair').addEventListener('click', () => { st.sub = 'pair'; render(); });
      return;
    }
    const body = { today: viewToday, money: viewMoney, people: viewPeople, invest: viewInvest, more: viewMore }[st.tab]();
    app.innerHTML = `
      <header class="top"><h1>${esc(body.title || TITLES[st.tab])}</h1>
        <button class="icon-btn ${showMode() ? 'on' : ''}" id="show" aria-pressed="${showMode()}" aria-label="${showMode() ? 'Show amounts and names' : 'Hide amounts and names (to show someone)'}">${showMode() ? icons.eyeOff : icons.eye}</button></header>
      <main>
        <div class="sync" id="sync-line"></div>
        ${showMode() ? '<div class="show-banner">Amounts and names are hidden. Tap the eye to see them again.</div>' : ''}
        ${body.html}
      </main>
      <nav class="tabs" aria-label="Sections">${TABS.map(([k, l]) => `<button data-tab="${k}" class="${st.tab === k ? 'on' : ''}" ${st.tab === k ? 'aria-current="page"' : ''}>${icons[k]}<span>${l}</span></button>`).join('')}</nav>`;
    renderSyncLine();
    app.querySelectorAll('[data-tab]').forEach(b => b.addEventListener('click', () => { st.tab = b.dataset.tab; st.sub = null; st.filter = ''; st.shown = PAGE; render(); window.scrollTo(0, 0); }));
    document.getElementById('show').addEventListener('click', () => { store.set(K.show, showMode() ? '0' : '1'); render(); });
    if (body.bind) body.bind();
  }
  function renderSyncLine() {
    const el = document.getElementById('sync-line'); if (!el) return;
    const s = st.sync; const at = store.get(K.synced);
    let text = 'Updated ' + when(at);
    if (s.state === 'busy') text = 'Syncing with your laptop…';
    else if (s.state === 'away') text = 'Laptop not on this Wi-Fi. Showing your copy from ' + when(at) + '.' + (s.msg ? ' ' + s.msg : '');
    else if (s.state === 'removed') text = s.msg;
    el.className = 'sync' + (s.state === 'away' || s.state === 'removed' ? ' warn' : '');
    el.innerHTML = `<span>${esc(text)}</span>${s.state === 'busy' ? '' : '<button id="sync-btn">Sync now</button>'}`;
    const b = document.getElementById('sync-btn'); if (b) b.addEventListener('click', () => sync(true));
  }

  // ------------------------------------------------------------------ Today
  function viewToday() {
    const d = st.data; const months = d.months || [];
    const m = months[Math.min(st.month, months.length - 1)] || { spend: [], income: 0, invested: 0, repaid: 0, label: '' };
    const spent = (m.spend || []).reduce((a, x) => a + x[1], 0);
    const kept = m.income - spent - m.invested - (m.repaid || 0);
    const parts = (m.spend || []).map((x, i) => ({ name: x[0], v: x[1], c: x[0] === 'Everything else' ? 'var(--s7)' : seriesColour(i) }));
    if (m.invested > 0) parts.push({ name: 'Invested', v: m.invested, c: 'var(--in)' });
    if (m.repaid > 0) parts.push({ name: 'Loan repaid', v: m.repaid, c: 'var(--s5)' });
    const owners = (d.people || []).map(p => Object.assign({}, p, { owes_me: Math.max(0, p.owes_me || 0), i_owe: Math.max(0, p.i_owe || 0) })).filter(p => p.owes_me > 0 || p.i_owe > 0).sort((a, b) => Math.max(b.owes_me, b.i_owe) - Math.max(a.owes_me, a.i_owe));
    const six = months.slice(0, 6).reverse();
    const top = Math.max(1, ...six.map(x => Math.max(x.income, x.spend.reduce((a, y) => a + y[1], 0), x.invested)));
    const nAcc = (d.accounts || []).length;
    return {
      title: d.owner && !showMode() ? 'Hello, ' + d.owner.split(' ')[0] : 'Today',
      html: `
        <p class="lead">You have <span class="amt">${inr(d.total)}</span> across ${nAcc} account${nAcc === 1 ? '' : 's'}.${d.owed ? ` Friends owe you <span class="amt pos">${inr(d.owed)}</span>.` : ''}</p>
        <div class="chips" role="tablist" aria-label="Month">${months.map((x, i) => `<button data-m="${i}" class="${i === st.month ? 'on' : ''}">${esc(x.label)}</button>`).join('')}</div>
        <section class="card">
          <h2>${m.income > 0 ? `Where ${esc(m.label.split(' ')[0])}'s <span class="amt">${inr(m.income)}</span> went` : esc(m.label)}</h2>
          ${parts.length ? `<div class="mixbar" role="img" aria-label="Spending by category">${parts.map(p => `<span style="flex:${p.v} 0 0;background:${p.c}"></span>`).join('')}${kept > 0 ? `<span style="flex:${kept} 0 0;background:transparent"></span>` : ''}</div>
          <div class="legend">${parts.map(p => `<div><span class="k"><span class="sw" style="background:${p.c}"></span>${esc(p.name)}</span><span class="amt">${inr(p.v)}</span></div>`).join('')}
            <div><span class="k"><span class="sw" style="background:var(--accent-soft)"></span>${kept >= 0 ? 'Kept' : 'Spent more than came in'}</span><span class="amt">${inr(kept)}</span></div></div>
          <p class="muted small" style="margin:10px 0 0">Spent ${inr(spent)} in all.</p>` : '<p class="empty">Nothing recorded this month yet.</p>'}
        </section>
        ${six.length > 1 ? `<section class="card"><h2>Six months</h2>
          <div class="legend" style="grid-template-columns:repeat(3,auto);justify-content:start;margin:0 0 4px"><span class="k"><span class="sw" style="background:var(--s1)"></span>Money in</span><span class="k"><span class="sw" style="background:var(--s2)"></span>Spent</span><span class="k"><span class="sw" style="background:var(--in)"></span>Invested</span></div>
          <div class="bars">${six.map(x => { const sp = x.spend.reduce((a, y) => a + y[1], 0); return `<div class="col"><div class="pair">
            <span style="height:${100 * x.income / top}%;background:var(--s1)"></span><span style="height:${100 * sp / top}%;background:var(--s2)"></span><span style="height:${100 * x.invested / top}%;background:var(--in)"></span></div><span class="lbl">${esc(x.label.slice(0, 3))}</span></div>`; }).join('')}</div></section>` : ''}
        <section class="card"><h2>Who owes what</h2>
          ${owners.length ? owners.slice(0, 6).map((p, i) => `<div class="row"><span class="name">${p.owes_me > 0 ? esc(who(p.name, i)) + ' owes you' : 'You owe ' + esc(who(p.name, i))}</span><span class="amt ${p.owes_me > 0 ? 'pos' : 'neg'}">${inr(Math.max(p.owes_me, p.i_owe))}</span></div>`).join('') : '<p class="empty">Nobody owes anything.</p>'}
        </section>`,
      bind() { app.querySelectorAll('[data-m]').forEach(b => b.addEventListener('click', () => { st.month = +b.dataset.m; render(); })); },
    };
  }

  // ------------------------------------------------------------------ Money
  function viewMoney() {
    const d = st.data;
    if (st.sub && st.sub.acct) return viewAccount(d.accounts.find(a => a.code === st.sub.acct));
    const groups = [];
    (d.accounts || []).forEach(a => { if (!groups.length || groups[groups.length - 1][0] !== a.group) groups.push([a.group, []]); groups[groups.length - 1][1].push(a); });
    const nw = d.total + (d.owed || 0) - (d.owe || 0);
    return {
      html: `<section class="card"><div class="muted small">Net worth</div><div class="hero-num amt">${inr(nw)}</div>
          <div class="muted small">Accounts${d.owed ? ', plus ' + inr(d.owed) + ' friends owe you' : ''}${d.owe ? ', minus ' + inr(d.owe) + ' you owe' : ''}. Investments at money put in.</div></section>
        ${groups.map(([g, list]) => `<div class="group-label">${esc(g)}</div><section class="card" style="padding:4px 16px">${list.map(a => `
          <button class="row" data-acct="${esc(a.code)}"><span class="name">${esc(a.name)}<span class="sub">${a.liability && a.balance > 0 ? 'to pay' : a.as_of ? 'till ' + day(a.as_of) : ''}</span></span>
            <span class="amt ${a.liability && a.balance > 0 ? 'neg' : ''}">${money(a.own, a.currency)}${a.liability && a.balance > 0 ? ' due' : ''}</span></button>`).join('')}</section>`).join('')}`,
      bind() { app.querySelectorAll('[data-acct]').forEach(b => b.addEventListener('click', () => { st.sub = { acct: b.dataset.acct }; st.filter = ''; st.shown = PAGE; render(); window.scrollTo(0, 0); })); },
    };
  }
  function viewAccount(a) {
    if (!a) { st.sub = null; return viewMoney(); }
    const all = (st.data.lines || {})[a.code] || [];
    const lines = all.filter(x => !st.filter || x[4] === st.filter);
    const filters = [['', 'All'], ['in', 'Money in'], ['out', 'Money out'], ['move', 'Moves'], ['ask', 'Needs answer']];
    return {
      title: a.name,
      html: `<button class="back" id="back">‹ All accounts</button>
        <section class="card"><div class="hero-num amt ${a.liability && a.balance > 0 ? 'neg' : ''}">${money(a.own, a.currency)}</div>
          <div class="muted small">${a.liability && a.balance > 0 ? 'to pay' : 'balance'}${a.as_of ? ', statement till ' + day(a.as_of, true) : ''}</div></section>
        <div class="chips">${filters.map(([k, l]) => `<button data-f="${k}" class="${st.filter === k ? 'on' : ''}">${l}</button>`).join('')}</div>
        <section class="card" style="padding:4px 16px">${lines.length ? lines.slice(0, st.shown).map(x => lineRow(x)).join('') : '<p class="empty">No lines of this kind.</p>'}</section>
        ${lines.length > st.shown ? `<button class="secondary" id="more" style="width:100%">Show ${Math.min(PAGE, lines.length - st.shown)} more (of ${lines.length})</button>` : ''}
        ${all.length >= 300 ? '<p class="muted tiny" style="text-align:center">The phone keeps the latest 300 lines per account. The laptop has them all.</p>' : ''}`,
      bind() {
        document.getElementById('back').addEventListener('click', () => { st.sub = null; render(); });
        app.querySelectorAll('[data-f]').forEach(b => b.addEventListener('click', () => { st.filter = b.dataset.f; st.shown = PAGE; render(); }));
        const m = document.getElementById('more'); if (m) m.addEventListener('click', () => { st.shown += PAGE; render(); });
      },
    };
  }
  function lineRow(x) {
    const [date, title, , goes, kind, amt] = x;
    const cls = amt > 0 && kind === 'in' ? 'pos' : amt < 0 && kind === 'out' ? 'neg' : '';
    const name = showMode() ? ({ in: 'Money in', out: 'Payment', move: 'Move between accounts', ask: 'Needs an answer' }[kind] || 'Line') : title;
    const sub = showMode() ? day(date) : day(date) + (goes ? ' · ' + goes : '');
    return `<div class="row"><span class="name">${esc(name)}<span class="sub">${esc(sub)}${kind === 'ask' ? ' · <strong>answer on the laptop</strong>' : ''}</span></span>
      <span class="amt ${cls}">${amt > 0 ? '+' : ''}${inr(amt)}</span></div>`;
  }

  // ------------------------------------------------------------------ People
  function viewPeople() {
    const ps = (st.data.people || []).map(p => Object.assign({}, p, { owes_me: Math.max(0, p.owes_me || 0), i_owe: Math.max(0, p.i_owe || 0) }))
      .sort((a, b) => Math.max(b.owes_me, b.i_owe) - Math.max(a.owes_me, a.i_owe));
    if (st.sub && st.sub.person) {
      const i = ps.findIndex(p => p.key === st.sub.person); const p = ps[i];
      if (!p) { st.sub = null; return viewPeople(); }
      return {
        title: who(p.name, i),
        html: `<button class="back" id="back">‹ All people</button>
          <section class="card"><div class="hero-num amt ${p.owes_me > 0 ? 'pos' : p.i_owe > 0 ? 'neg' : ''}">${inr(p.owes_me > 0 ? p.owes_me : p.i_owe)}</div>
            <div class="muted small">${p.owes_me > 0 ? 'owes you' : p.i_owe > 0 ? 'you owe' : 'all settled'}</div></section>
          <section class="card" style="padding:4px 16px">${(p.lines || []).map(l => `<div class="row"><span class="name">${esc(showMode() ? (l[2] > 0 ? 'Money to them' : 'Money from them') : l[3])}<span class="sub">${day(l[0], true)} · ${esc(l[1])}</span></span><span class="amt">${l[2] > 0 ? '+' : ''}${inr(l[2])}</span></div>`).join('') || '<p class="empty">No lines.</p>'}</section>`,
        bind() { document.getElementById('back').addEventListener('click', () => { st.sub = null; render(); }); },
      };
    }
    const owed = ps.reduce((a, p) => a + p.owes_me, 0), owe = ps.reduce((a, p) => a + p.i_owe, 0);
    return {
      html: `<section class="card" style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
          <div><div class="muted small">Friends owe you</div><div class="hero-num amt pos" style="font-size:1.5rem">${inr(owed)}</div></div>
          <div><div class="muted small">You owe</div><div class="hero-num amt neg" style="font-size:1.5rem">${inr(owe)}</div></div></section>
        <section class="card" style="padding:4px 16px">${ps.map((p, i) => `<button class="row" data-p="${esc(p.key)}"><span class="name">${esc(who(p.name, i))}<span class="sub">${p.owes_me > 0 ? 'owes you' : p.i_owe > 0 ? 'you owe' : 'settled'}</span></span>
          <span class="amt ${p.owes_me > 0 ? 'pos' : p.i_owe > 0 ? 'neg' : 'muted'}">${p.owes_me || p.i_owe ? inr(Math.max(p.owes_me, p.i_owe)) : '—'}</span></button>`).join('') || '<p class="empty">No people yet.</p>'}</section>`,
      bind() { app.querySelectorAll('[data-p]').forEach(b => b.addEventListener('click', () => { st.sub = { person: b.dataset.p }; render(); window.scrollTo(0, 0); })); },
    };
  }

  // ------------------------------------------------------------------ Investments
  function viewInvest() {
    const v = st.data.investments || { platforms: [], months: [], total: 0 };
    if (st.sub && st.sub.plat != null) {
      const p = v.platforms[st.sub.plat];
      if (!p) { st.sub = null; return viewInvest(); }
      return {
        title: p.name,
        html: `<button class="back" id="back">‹ All platforms</button>
          <section class="card"><div class="hero-num amt">${inr(p.invested)}</div><div class="muted small">money put in${p.as_of ? ' · holdings as on ' + day(p.as_of, true) : ''}</div></section>
          <section class="card" style="padding:4px 16px">${p.holdings.map(h => `<div class="row"><span class="name">${esc(h.name)}<span class="sub">${h.qty != null ? 'qty ' + esc(Number(h.qty).toLocaleString('en-IN', { maximumFractionDigits: 4 })) : ''}${h.current ? ' · report value ' + inr(h.current) : ''}</span></span><span class="amt">${p.currency && p.currency !== 'INR' ? money(h.invested, p.currency) : inr(h.invested)}</span></div>`).join('') || '<p class="empty">No holdings detail yet.</p>'}</section>`,
        bind() { document.getElementById('back').addEventListener('click', () => { st.sub = null; render(); }); },
      };
    }
    const ms = (v.months || []).slice(-12);
    const top = Math.max(1, ...ms.map(m => Math.max(m.in, m.out)));
    return {
      html: `<section class="card"><div class="muted small">Total invested</div><div class="hero-num amt">${inr(v.total)}</div><div class="muted small">Money put in, not today's market value.</div></section>
        <section class="card" style="padding:4px 16px">${v.platforms.map((p, i) => `<button class="row" data-pl="${i}"><span class="name">${esc(p.name)}<span class="sub">${p.holdings.length} holding${p.holdings.length === 1 ? '' : 's'}</span></span><span class="amt">${inr(p.invested)}</span></button>`).join('') || '<p class="empty">No investment accounts.</p>'}</section>
        ${ms.length ? `<section class="card"><h2>Month by month</h2><div class="bars">${ms.map(m => `<div class="col"><div class="pair"><span style="height:${100 * m.in / top}%;background:var(--s1)"></span><span style="height:${100 * m.out / top}%;background:var(--s3)"></span></div><span class="lbl">${esc(m.label.slice(0, 3))}</span></div>`).join('')}</div>
          <div class="legend" style="grid-template-columns:repeat(2,auto);justify-content:start"><span class="k"><span class="sw" style="background:var(--s1)"></span>Put in</span><span class="k"><span class="sw" style="background:var(--s3)"></span>Taken out</span></div></section>` : ''}`,
      bind() { app.querySelectorAll('[data-pl]').forEach(b => b.addEventListener('click', () => { st.sub = { plat: +b.dataset.pl }; render(); window.scrollTo(0, 0); })); },
    };
  }

  // ------------------------------------------------------------------ More: budgets, money story, this phone
  function viewMore() {
    const d = st.data; const story = d.story || {}; const rows = story.rows || [];
    const p = pairing() || {};
    let spark = '';
    if (rows.length > 1) {
      const vals = rows.map(r => r.networth || 0); const lo = Math.min(...vals), hi = Math.max(...vals); const span = hi - lo || 1;
      const pts = vals.map((v, i) => `${(i / (vals.length - 1)) * 100},${90 - ((v - lo) / span) * 80 - 5}`).join(' ');
      spark = `<svg class="spark" viewBox="0 0 100 90" preserveAspectRatio="none" role="img" aria-label="Net worth over time"><polyline points="${pts}" fill="none" stroke="var(--s1)" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
        <div class="row" style="border:0;padding:4px 0;min-height:0"><span class="muted tiny">${esc(rows[0].label)}</span><span class="muted tiny">${esc(rows[rows.length - 1].label)}</span></div>`;
    }
    const where = story.where || []; const wtop = Math.max(1, ...where.map(x => x[1]));
    return {
      html: `
        <section class="card"><h2>Budgets this month</h2>
          ${(d.budgets || []).length ? d.budgets.map(b => { const pct = b.budget ? Math.min(100, 100 * b.spent / b.budget) : 0; return `<div style="margin-bottom:12px"><div class="row" style="border:0;padding:0;min-height:0"><span>${esc(b.name)}</span><span class="small"><span class="amt">${inr(b.spent)}</span> of ${inr(b.budget)}</span></div><div class="meter ${b.left < 0 ? 'over' : ''}"><span style="width:${pct}%"></span></div><div class="tiny ${b.left < 0 ? 'neg' : 'muted'}">${b.left < 0 ? inr(-b.left) + ' over' : inr(b.left) + ' left'}</div></div>`; }).join('') : '<p class="empty">No budgets. Set them on the laptop (Plan → Budgets).</p>'}
        </section>
        ${rows.length ? `<section class="card"><h2>Net worth over time</h2><div class="hero-num amt" style="font-size:1.5rem">${inr(rows[rows.length - 1].networth)}</div>${spark}</section>` : ''}
        ${where.length ? `<section class="card"><h2>Where the money goes</h2><p class="muted tiny" style="margin-top:-6px">Last 12 months</p>${where.map((x, i) => `<div style="margin:8px 0"><div class="row" style="border:0;padding:0;min-height:0"><span class="small">${esc(x[0])}</span><span class="small amt">${inr(x[1])}</span></div><div class="meter"><span style="width:${100 * x[1] / wtop}%;background:${seriesColour(i)}"></span></div></div>`).join('')}</section>` : ''}
        ${(story.highlights || []).length ? `<section class="card"><h2>Highlights</h2>${story.highlights.map(h => `<div class="row"><span class="name">${esc(h[0])}<span class="sub">${esc(h[1])}</span></span><span class="amt">${inr(h[2])}</span></div>`).join('')}</section>` : ''}
        <section class="card"><h2>This phone</h2>
          <div class="row"><span class="name">Laptop<span class="sub">${esc((p.hosts || []).join(', '))}${p.port ? ', port ' + p.port : ''}</span></span></div>
          <div class="row"><span class="name">Last synced<span class="sub">${esc(when(store.get(K.synced)))}${d.made ? ' · copy made ' + esc(when(d.made)) : ''}</span></span><button class="secondary" id="sync2" style="min-height:40px;padding:6px 14px">Sync now</button></div>
          <div class="row"><span class="name">Show to someone<span class="sub">The eye button hides amounts and names</span></span><button class="secondary" id="show2" style="min-height:40px;padding:6px 14px">${showMode() ? 'Show' : 'Hide'}</button></div>
          <div class="row"><span class="name">Lock now</span><button class="secondary" id="lock" style="min-height:40px;padding:6px 14px">Lock</button></div>
          <div class="row"><span class="name">Pair again<span class="sub">If the laptop changed or this phone was removed</span></span><button class="secondary" id="repair" style="min-height:40px;padding:6px 14px">Pair</button></div>
          <div class="row"><span class="name">Remove everything from this phone<span class="sub">Deletes the copy, the pairing and the PIN here</span></span><button class="secondary" id="wipe" style="min-height:40px;padding:6px 14px;color:var(--out)">Remove</button></div>
          <p class="muted tiny" style="margin:8px 0 0">Read-only copy. Import statements and answer questions on the laptop; the phone picks them up at the next sync.</p>
        </section>`,
      bind() {
        document.getElementById('sync2').addEventListener('click', () => sync(true));
        document.getElementById('show2').addEventListener('click', () => { store.set(K.show, showMode() ? '0' : '1'); render(); });
        document.getElementById('lock').addEventListener('click', () => { st.unlocked = false; render(); });
        document.getElementById('repair').addEventListener('click', () => { st.sub = 'pair'; st.pairErr = ''; render(); });
        document.getElementById('wipe').addEventListener('click', () => {
          if (!confirm('Remove the copy, pairing and PIN from this phone? Your laptop keeps everything.')) return;
          Object.values(K).forEach(store.del); st.data = null; st.unlocked = false; st.sub = null; render();
        });
      },
    };
  }

  // ------------------------------------------------------------------ lifecycle: lock when away, Android back button
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { st.hiddenAt = Date.now(); return; }
    if (st.unlocked && st.hiddenAt && Date.now() - st.hiddenAt > LOCK_AFTER_MS) { st.unlocked = false; render(); }
    else if (st.unlocked && pairing()) sync(false);
  });
  const App = plugin('App');
  if (App && App.addListener) {
    App.addListener('backButton', () => {
      if (st.sub) { st.sub = null; render(); }
      else if (st.tab !== 'today') { st.tab = 'today'; render(); }
      else if (App.minimizeApp) App.minimizeApp();
    });
  }
  // In the Android app the full hisabh engine runs inside the app: wait for it, then open it. (In a browser, this
  // file is the read-only viewer that syncs from the laptop, as before.)
  if (native) {
    app.innerHTML = '<section class="gate"><div class="brand">hisabh</div><p class="muted" id="boot">Starting…</p></section>';
    const ENGINE = 'http://127.0.0.1:8765';
    const t0 = Date.now();
    (async function wait() {
      try {
        const r = await fetchWithTimeout(ENGINE + '/login', {}, 3000);
        if (r.status < 500) { window.location.replace(ENGINE + '/'); return; }
      } catch (e) { /* not up yet */ }
      const s = Math.round((Date.now() - t0) / 1000);
      const el = document.getElementById('boot');
      if (el) el.textContent = s < 8 ? 'Starting…' : s < 40 ? 'Starting… the first start after installing takes up to a minute.' : 'Still starting. If this stays, close the app and open it again.';
      setTimeout(wait, 700);
    })();
  } else {
    render();
  }
})();
