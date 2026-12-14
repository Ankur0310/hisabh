import React, { useEffect, useRef, useState } from 'react';
import { Camera, Check, Copy, ExternalLink, Lock, Pause, Play, Plus, Smartphone, Trash2 } from 'lucide-react';
import { getJSON, postForm, sendJSON } from '../api/client';
import { useLoad } from '../api/money';
import { CategoryIcon } from '../components/CategoryIcon';
import { FingerprintCard } from '../components/FingerprintCard';
import { MailCard } from '../components/MailCard';
import { SmsCard } from '../components/SmsCard';
import { Btn, Card, CardHead, Empty, ErrorNote, Field, Input, Note, Select, Spinner, SubTabs, Textarea } from '../components/ui';

export type SettingsTab = 'general' | 'rules' | 'categories' | 'phone' | 'feedback';

interface Props {
  isMobile: boolean;
  isPhone: boolean;
  activeTab: SettingsTab;
  onChangeTab: (t: SettingsTab) => void;
  onToast: (m: string) => void;
  onLockNow: () => void;
  onAddAccount?: () => void;
}

const useAct = (onToast: (m: string) => void, after: () => void) => {
  const [busy, setBusy] = useState<string | null>(null);
  const act = async (key: string, action: string, fields: [string, string][] = []) => {
    setBusy(key);
    try {
      const m = await postForm(action, fields);
      if (m) onToast(m);
      after();
      return true;
    } catch (e) {
      onToast(String((e as Error).message));
      return false;
    } finally {
      setBusy(null);
    }
  };
  return { busy, act };
};

// ---------------------------------------------------------------- general
interface General {
  owner: string;
  fullName: string;
  device: string;
  passwords: Record<string, number>;
  transactions: number;
  backups: string[];
  rates: Record<string, string>;
}

const GeneralTab: React.FC<Props> = ({ isMobile, onToast, onLockNow }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<General>(() => getJSON('/settings'), [reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [name, setName] = useState('');
  const [full, setFull] = useState('');
  const [rates, setRates] = useState<Record<string, string>>({});
  const [pin, setPin] = useState({ current: '', pin: '', confirm: '' });
  const [restore, setRestore] = useState({ name: '', confirm: '' });
  const [fresh, setFresh] = useState('');

  useEffect(() => {
    if (!d) return;
    setName(d.owner);
    setFull(d.fullName);
    setRates(d.rates);
    setRestore((r) => ({ ...r, name: r.name || d.backups[0] || '' }));
  }, [d]);

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  return (
    <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
      <div className="min-w-0 space-y-5">
        <Card>
          <CardHead title="Profile" />
          <div className="mt-4 space-y-3">
            <Field label="Name">
              <Input value={name} onChange={(e) => setName(e.target.value)} />
            </Field>
            <Field label="Full name as on bank statements" hint="Used to spot transfers between your own accounts (e.g. IMPS/…/ASHAVERMA/…).">
              <Input value={full} onChange={(e) => setFull(e.target.value)} placeholder="e.g. Asha Verma" />
            </Field>
            <Btn primary busy={busy === 'profile'} onClick={() => act('profile', '/settings/profile', [['name', name], ['full_name', full]])}>
              Save profile
            </Btn>
          </div>
        </Card>
        <FingerprintCard onToast={onToast} />
        <MailCard onToast={onToast} />
        <Card>
          <CardHead title="Exchange rates" sub="For accounts in other currencies; totals show in rupees at these rates." />
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
            {Object.keys(d.rates).map((c) => (
              <Field key={c} label={`₹ for 1 ${c}`}>
                <Input inputMode="decimal" placeholder="not used" value={rates[c] ?? ''} onChange={(e) => setRates((r) => ({ ...r, [c]: e.target.value }))} />
              </Field>
            ))}
          </div>
          <div className="mt-3">
            <Btn busy={busy === 'rates'} onClick={() => act('rates', '/settings/rates', Object.entries(rates).map(([c, v]) => [`rate_${c}`, v] as [string, string]))}>
              Save rates
            </Btn>
          </div>
        </Card>
        <Card>
          <CardHead title="Change PIN" />
          <div className="mt-4 space-y-3">
            {(['current', 'pin', 'confirm'] as const).map((k) => (
              <Field key={k} label={{ current: 'Current PIN', pin: 'New PIN', confirm: 'Confirm new PIN' }[k]}>
                <Input type="password" inputMode="numeric" value={pin[k]} onChange={(e) => setPin((p) => ({ ...p, [k]: e.target.value }))} />
              </Field>
            ))}
            <Btn
              primary
              busy={busy === 'pin'}
              disabled={!pin.current || pin.pin.length < 4}
              onClick={() => act('pin', '/settings/pin', [['current', pin.current], ['pin', pin.pin], ['confirm', pin.confirm]]).then(() => setPin({ current: '', pin: '', confirm: '' }))}
            >
              Change PIN
            </Btn>
          </div>
        </Card>
      </div>
      <div className="min-w-0 space-y-5">
        <Card>
          <CardHead title="Lock" sub="Ask for the PIN again now. The app also locks itself after a while without use." />
          <div className="mt-3">
            <Btn dark onClick={onLockNow}>
              <Lock size={13} /> Lock now
            </Btn>
          </div>
        </Card>
        <Card>
          <CardHead title="Saved statement passwords" sub="Stored encrypted with a key made from your PIN; usable only while the app is unlocked." />
          {Object.keys(d.passwords).length ? (
            <>
              <div className="mt-3 divide-y divide-slate-100">
                {Object.entries(d.passwords).map(([n, c]) => (
                  <div key={n} className="flex justify-between py-2 text-xs">
                    <span>{n}</span>
                    <span className="font-mono">{c}</span>
                  </div>
                ))}
              </div>
              <div className="mt-3">
                <Btn
                  danger
                  busy={busy === 'pw'}
                  onClick={() => window.confirm('Delete all saved statement passwords?') && act('pw', '/settings/passwords/clear')}
                >
                  Delete all saved passwords
                </Btn>
              </div>
            </>
          ) : (
            <p className="mt-3 text-xs text-slate-500">None saved yet. They're saved when you unlock a file with “Remember” ticked.</p>
          )}
        </Card>
        <Card>
          <CardHead title="Backups" sub="A copy of everything, kept in your data folder on this device." />
          <div className="mt-3 flex flex-wrap gap-2">
            <Btn busy={busy === 'backup'} onClick={() => act('backup', '/settings/backup')}>
              Make a backup now
            </Btn>
          </div>
          {d.backups.length > 0 && (
            <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
              <Field label="Restore a backup">
                <Select value={restore.name} onChange={(e) => setRestore((r) => ({ ...r, name: e.target.value }))}>
                  {d.backups.map((b) => (
                    <option key={b} value={b}>
                      {b}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Type RESTORE to confirm" hint="Your data as it is now is saved first.">
                <Input value={restore.confirm} onChange={(e) => setRestore((r) => ({ ...r, confirm: e.target.value }))} />
              </Field>
              <Btn danger busy={busy === 'restore'} disabled={restore.confirm.trim().toUpperCase() !== 'RESTORE'} onClick={() => act('restore', '/settings/restore', [['name', restore.name], ['confirm', restore.confirm]])}>
                Restore
              </Btn>
            </div>
          )}
        </Card>
        <Card>
          <CardHead title="Start fresh" sub={`Delete all ${d.transactions} transactions and imports. Accounts and settings stay.`} />
          <div className="mt-3 flex flex-wrap items-end gap-2">
            <Field label="Type DELETE to confirm" className="w-48">
              <Input value={fresh} onChange={(e) => setFresh(e.target.value)} />
            </Field>
            <Btn danger busy={busy === 'fresh'} disabled={fresh.trim().toUpperCase() !== 'DELETE'} onClick={() => act('fresh', '/settings/start-fresh', [['confirm', fresh]]).then(() => setFresh(''))}>
              Delete everything
            </Btn>
          </div>
        </Card>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------- rules
interface RulesData {
  rules: { id: number; counterparty_key: string; counterparty_name: string; direction: string; is_enabled: boolean; times_applied: number; label: string }[];
  total: number;
  matching: number;
  page: number;
  pages: number;
  setas: Record<'out' | 'in', [string, [string, string][]][]>;
  categories: { id: number; name: string }[];
}

const RulesTab: React.FC<Props> = ({ isMobile, onToast }) => {
  const [q, setQ] = useState('');
  const [query, setQuery] = useState('');
  const [cat, setCat] = useState('');
  const [page, setPage] = useState(1);
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<RulesData>(() => getJSON('/rules', { q: query, cat, page }), [query, cat, page, reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [add, setAdd] = useState({ payee: '', direction: 'out', value: '' });

  useEffect(() => {
    const t = setTimeout(() => {
      setQuery(q);
      setPage(1);
    }, 250);
    return () => clearTimeout(t);
  }, [q]);

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  return (
    <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
      <Card className={isMobile ? '' : 'col-span-8'} pad={false}>
        <div className="p-4 sm:p-5">
          <CardHead title={`Your rules (${d.total})`} sub="A rule sends every line from one payee to the same category. Rules come from your answers; they never change what you set yourself." />
          <div className="mt-4 flex flex-wrap gap-2">
            <Input type="search" placeholder="Find a payee" value={q} onChange={(e) => setQ(e.target.value)} className="!w-auto min-w-[180px] flex-1" />
            <Select value={cat} onChange={(e) => { setCat(e.target.value); setPage(1); }} className="!w-auto">
              <option value="">Any category</option>
              {d.categories.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <div className="divide-y divide-slate-100 border-t border-slate-100">
          {d.rules.length === 0 && <Empty title="No rules match" />}
          {d.rules.map((r) => (
            <div key={r.id} className={`flex items-center justify-between gap-3 px-4 py-3 sm:px-5 ${r.is_enabled ? '' : 'opacity-50'}`}>
              <div className="min-w-0">
                <div className="truncate text-xs font-semibold text-slate-900">{r.counterparty_name || r.counterparty_key}</div>
                <div className="flex min-w-0 items-center gap-1.5 text-[12px] text-slate-500">
                  <CategoryIcon category={r.label} size={12} />
                  <span className="truncate">
                    {r.direction === 'in' ? 'In' : 'Out'} → {r.label}
                  </span>
                  <span className="shrink-0">· used {r.times_applied}×</span>
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-1">
                <button
                  type="button"
                  aria-label={r.is_enabled ? 'Pause' : 'Enable'}
                  title={r.is_enabled ? 'Pause' : 'Enable'}
                  onClick={() => act(`t${r.id}`, `/settings/rules/${r.id}/toggle`)}
                  className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"
                >
                  {r.is_enabled ? <Pause size={14} /> : <Play size={14} />}
                </button>
                <button
                  type="button"
                  aria-label="Delete"
                  title="Delete"
                  onClick={() => window.confirm('Delete this rule?') && act(`d${r.id}`, `/settings/rules/${r.id}/delete`)}
                  className="rounded-lg p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
          ))}
        </div>
        {d.pages > 1 && (
          <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-xs sm:px-5">
            <span className="text-slate-500">
              {d.matching} rules · page {d.page} of {d.pages}
            </span>
            <div className="flex gap-2">
              <Btn small disabled={d.page <= 1} onClick={() => setPage((p) => p - 1)}>
                Previous
              </Btn>
              <Btn small disabled={d.page >= d.pages} onClick={() => setPage((p) => p + 1)}>
                Next
              </Btn>
            </div>
          </div>
        )}
      </Card>
      <Card className={isMobile ? '' : 'col-span-4 self-start'}>
        <CardHead title="Add a rule" />
        <div className="mt-4 space-y-3">
          <Field label="Payee, as your bank shows it">
            <Input value={add.payee} maxLength={80} placeholder="e.g. Yogesh K" onChange={(e) => setAdd({ ...add, payee: e.target.value })} />
          </Field>
          <Field label="Money">
            <Select value={add.direction} onChange={(e) => setAdd({ ...add, direction: e.target.value, value: '' })}>
              <option value="out">Going out (I pay them)</option>
              <option value="in">Coming in (they pay me)</option>
            </Select>
          </Field>
          <Field label="Becomes">
            <Select value={add.value} onChange={(e) => setAdd({ ...add, value: e.target.value })}>
              <option value="">Choose…</option>
              {d.setas[add.direction as 'out' | 'in'].map(([g, opts]) => (
                <optgroup key={g} label={g}>
                  {opts.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </optgroup>
              ))}
            </Select>
          </Field>
          <Btn
            primary
            busy={busy === 'add'}
            disabled={!add.payee.trim() || !add.value}
            onClick={() => act('add', '/settings/rules/add', [['payee', add.payee], ['direction', add.direction], ['value', add.value]]).then((ok) => ok && setAdd({ payee: '', direction: add.direction, value: '' }))}
          >
            <Plus size={13} /> Add rule
          </Btn>
        </div>
      </Card>
    </div>
  );
};

// ---------------------------------------------------------------- categories
interface Cat {
  id: number;
  name: string;
  kind: string;
  is_hidden: boolean;
  is_default: boolean;
  count: number;
}
interface CatsData {
  groups: (Cat & { children: Cat[] })[];
}

const CatRow: React.FC<{ c: Cat; sub?: boolean; busy: string | null; act: (k: string, a: string, f?: [string, string][]) => Promise<boolean> }> = ({ c, sub, busy, act }) => {
  const [name, setName] = useState(c.name);
  const [editing, setEditing] = useState(false);
  useEffect(() => setName(c.name), [c.name]);
  return (
    <div className={`flex items-center justify-between gap-2 py-2 ${sub ? 'pl-7' : ''} ${c.is_hidden ? 'opacity-50' : ''}`}>
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <CategoryIcon category={c.name} size={13} />
        {editing ? (
          <form
            className="flex min-w-0 flex-1 gap-1.5"
            onSubmit={(e) => {
              e.preventDefault();
              act(`r${c.id}`, `/settings/categories/${c.id}/rename`, [['name', name]]).then(() => setEditing(false));
            }}
          >
            <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} className="!py-1" />
            <Btn small primary type="submit" busy={busy === `r${c.id}`}>
              <Check size={12} />
            </Btn>
          </form>
        ) : (
          <button type="button" onClick={() => setEditing(true)} className={`min-w-0 truncate text-left text-xs hover:underline ${sub ? 'text-slate-700' : 'font-semibold text-slate-900'}`}>
            {c.name}
          </button>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <span className="font-mono text-[12px] text-slate-400">{c.count}</span>
        <button type="button" onClick={() => act(`h${c.id}`, `/settings/categories/${c.id}/toggle`)} className="text-[12px] font-medium text-indigo-600 hover:underline">
          {c.is_hidden ? 'Show' : 'Hide'}
        </button>
      </div>
    </div>
  );
};

const CategoriesTab: React.FC<Props> = ({ isMobile, onToast }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<CatsData>(() => getJSON('/categories/all'), [reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [add, setAdd] = useState({ name: '', parent: '', kind: 'expense' });
  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  return (
    <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
      <div className={`min-w-0 space-y-5 ${isMobile ? '' : 'col-span-8'}`}>
        {(['expense', 'income'] as const).map((k) => (
          <Card key={k}>
            <CardHead title={k === 'expense' ? 'Spending' : 'Money in'} sub="Tap a name to rename it. The number is how many lines use it." />
            <div className="mt-3 divide-y divide-slate-100">
              {d.groups
                .filter((g) => g.kind === k)
                .map((g) => (
                  <div key={g.id} className="py-1">
                    <CatRow c={g} busy={busy} act={act} />
                    {g.children.map((c) => (
                      <CatRow key={c.id} c={c} sub busy={busy} act={act} />
                    ))}
                  </div>
                ))}
            </div>
          </Card>
        ))}
      </div>
      <Card className={isMobile ? '' : 'col-span-4 self-start'}>
        <CardHead title="Add a category" />
        <div className="mt-4 space-y-3">
          <Field label="Name">
            <Input value={add.name} placeholder="e.g. Café fund" onChange={(e) => setAdd({ ...add, name: e.target.value })} />
          </Field>
          <Field label="Inside">
            <Select value={add.parent} onChange={(e) => setAdd({ ...add, parent: e.target.value })}>
              <option value="">Top level</option>
              {d.groups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </Select>
          </Field>
          {!add.parent && (
            <Field label="Kind">
              <Select value={add.kind} onChange={(e) => setAdd({ ...add, kind: e.target.value })}>
                <option value="expense">Spending</option>
                <option value="income">Money in</option>
              </Select>
            </Field>
          )}
          <Btn
            primary
            busy={busy === 'add'}
            disabled={!add.name.trim()}
            onClick={() => act('add', '/settings/categories/add', [['name', add.name], ['parent_id', add.parent], ['kind', add.kind]]).then((ok) => ok && setAdd({ ...add, name: '' }))}
          >
            <Plus size={13} /> Add category
          </Btn>
        </div>
      </Card>
    </div>
  );
};

// ---------------------------------------------------------------- phone
interface PhoneData {
  device: string;
  peer: { hosts: string[] } | null;
  recent: { at: string; peer: string; got: number; sent?: number; report: { what: string; kept: string; why: string }[] }[];
  version: { name: string; code: number } | null;
  on?: boolean;
  running?: boolean;
  allowed?: boolean;
  port?: number;
  hosts?: string[];
  firewall?: string;
  devices?: { id: string; name: string; added: string; seen: string | null }[];
}

declare global {
  interface Window {
    qrcode?: (t: number, e: string) => { addData: (s: string) => void; make: () => void; createSvgTag: (o: object) => string };
    BarcodeDetector?: new (o: { formats: string[] }) => { detect: (v: HTMLVideoElement) => Promise<{ rawValue: string }[]> };
  }
}

const QR: React.FC<{ text: string }> = ({ text }) => {
  const [svg, setSvg] = useState('');
  useEffect(() => {
    const draw = () => {
      if (!window.qrcode) return;
      const q = window.qrcode(0, 'M');
      q.addData(text);
      q.make();
      setSvg(q.createSvgTag({ cellSize: 5, margin: 0, scalable: true }));
    };
    if (window.qrcode) draw();
    else {
      const s = document.createElement('script');
      s.src = '/static/vendor/qrcode.js';
      s.onload = draw;
      document.head.appendChild(s);
    }
  }, [text]);
  return <div className="mx-auto w-56 max-w-full rounded-xl bg-white p-3 [&_svg]:h-auto [&_svg]:w-full" dangerouslySetInnerHTML={{ __html: svg }} />;
};

const Recent: React.FC<{ recent: PhoneData['recent'] }> = ({ recent }) => (
  <Card>
    <CardHead title="Recent syncs" sub="When the same thing changed on both devices, the newer change is kept and listed here." />
    <div className="mt-3 divide-y divide-slate-100">
      {recent.length === 0 && <p className="py-2 text-xs text-slate-500">No sync yet.</p>}
      {recent.map((r, i) => (
        <div key={i} className="py-2.5 text-xs">
          <div>
            <strong>{new Date(r.at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</strong> with the {r.peer}: {r.got} change{r.got === 1 ? '' : 's'} came in
            {r.sent ? `, ${r.sent} went out` : ''}.
          </div>
          {r.report.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-[12px] text-slate-600">
              {r.report.map((o, j) => (
                <li key={j}>
                  {o.what}: kept the {o.kept}'s version <span className="text-slate-400">({o.why})</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
    </div>
  </Card>
);

const PhoneTab: React.FC<Props & { first?: boolean }> = ({ isMobile, onToast, first, onAddAccount }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<PhoneData>(() => getJSON('/phone'), [reload]);
  const { busy, act } = useAct(onToast, () => setReload((r) => r + 1));
  const [pairName, setPairName] = useState('My phone');
  const [qr, setQr] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [scan, setScan] = useState<string | null>(null);
  const video = useRef<HTMLVideoElement>(null);
  const [update, setUpdate] = useState<string | null>(null);

  const startScan = async () => {
    if (!window.BarcodeDetector || !navigator.mediaDevices?.getUserMedia) {
      setScan('This phone has no barcode reader. Point Google Lens at the QR code, copy the text, and paste it below.');
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
    } catch {
      setScan('The camera is not available. Allow camera access for hisabh, or use Google Lens.');
      return;
    }
    const det = new window.BarcodeDetector({ formats: ['qr_code'] });
    const v = video.current!;
    v.srcObject = stream;
    v.style.display = 'block';
    await v.play();
    setScan('Point at the QR code on the laptop…');
    const stop = () => {
      stream.getTracks().forEach((t) => t.stop());
      v.style.display = 'none';
    };
    const look = async () => {
      try {
        const hit = (await det.detect(v)).map((c) => c.rawValue).find((x) => x.includes('"app":"hisabh"'));
        if (hit) {
          stop();
          setScan('Found it. Pairing…');
          setText(hit);
          await act('peer', '/settings/phone/peer', [['text', hit]]);
          setScan(null);
          return;
        }
      } catch {
        /* frame not ready */
      }
      if (v.style.display !== 'none') requestAnimationFrame(look);
    };
    look();
  };

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;

  if (d.device === 'phone') {
    return (
      <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
        <div className="min-w-0 space-y-5">
          <Card>
            <CardHead title={<span className="inline-flex items-center gap-2"><Smartphone size={15} /> Sync with your laptop</span>} />
            {d.peer ? (
              <div className="mt-3 space-y-3 text-xs text-slate-700">
                <p>Paired with the laptop at {d.peer.hosts.join(', ')}. Keep both on the same Wi-Fi, with hisabh open on the laptop. If the laptop's address changes, sync finds it again.</p>
                <Btn primary busy={busy === 'sync'} onClick={() => act('sync', '/settings/phone/sync-now')}>
                  Sync now
                </Btn>
                <p className="text-[12px] text-slate-500">Changes go both ways. If the same thing changed on both, the newer change wins and is listed under Recent syncs.</p>
                <button type="button" className="text-[12px] font-medium text-rose-600 hover:underline" onClick={() => window.confirm('Stop syncing with this laptop? Your data here stays.') && act('forget', '/settings/phone/peer/forget')}>
                  Forget this laptop
                </button>
              </div>
            ) : (
              <div className="mt-3 space-y-3 text-xs text-slate-700">
                {first && <p className="text-sm font-semibold text-slate-900">Welcome! Let's bring your money here from your laptop.</p>}
                <ol className="list-decimal space-y-1 pl-5">
                  <li>On the laptop, open hisabh: Settings → Phone → Turn on → Pair a phone.</li>
                  <li>Tap Scan the QR code and point the phone at the laptop's screen.</li>
                  <li>Keep the phone on the same Wi-Fi as the laptop.</li>
                </ol>
                <Note>The code holds the key to your data: don't send it by WhatsApp or email.</Note>
                <Btn primary onClick={startScan}>
                  <Camera size={13} /> Scan the QR code
                </Btn>
                <video ref={video} playsInline muted className="hidden max-h-[50vh] w-full rounded-xl bg-black" style={{ display: 'none' }} />
                {scan && <p className="text-[12px] text-slate-500">{scan}</p>}
                <Field label="Or paste the pairing text">
                  <Textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder='{"v":1,"app":"hisabh",…}' className="font-mono !text-[12px]" />
                </Field>
                <Btn busy={busy === 'peer'} disabled={!text.trim()} onClick={() => act('peer', '/settings/phone/peer', [['text', text]])}>
                  Pair and sync
                </Btn>
              </div>
            )}
          </Card>
          <SmsCard onToast={onToast} onAddAccount={onAddAccount} />
        </div>
        <div className="min-w-0 space-y-5">
          <Card>
            <CardHead title="App updates" sub={d.version ? `This is hisabh ${d.version.name}.` : 'Updates are checked from inside the phone app.'} />
            <div className="mt-3 space-y-2">
              {update ? (
                <>
                  <p className="text-xs text-slate-700">
                    <strong>hisabh {update} is ready.</strong> It installs over this one: your data, PIN and pairing stay.
                  </p>
                  <Btn primary busy={busy === 'install'} onClick={() => act('install', '/settings/phone/update/install')}>
                    Update now
                  </Btn>
                </>
              ) : (
                <Btn
                  busy={busy === 'check'}
                  onClick={async () => {
                    try {
                      const res = await fetch('/settings/phone/update/check', { method: 'POST', credentials: 'same-origin' });
                      const u = new URL(res.url);
                      const up = u.searchParams.get('update');
                      if (up) setUpdate(up);
                      else onToast(u.searchParams.get('msg') ?? u.searchParams.get('error') ?? 'Checked.');
                    } catch (e) {
                      onToast(String((e as Error).message));
                    }
                  }}
                >
                  Check for updates
                </Btn>
              )}
              <p className="text-[12px] text-slate-500">Downloads the newest app from GitHub and opens Android's installer; you tap Update there.</p>
            </div>
          </Card>
          <Recent recent={d.recent} />
        </div>
      </div>
    );
  }

  return (
    <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
      <div className="min-w-0 space-y-5">
        {qr && (
          <Card className="text-center">
            <h2 className="font-display text-base font-semibold text-slate-900">Scan this with the hisabh phone app</h2>
            <div className="mt-4">
              <QR text={qr} />
            </div>
            <p className="mx-auto mt-3 max-w-sm text-[12px] text-slate-500">
              It is shown only now and holds the key that unlocks your copy, so don't share a photo of it.
            </p>
            <div className="mt-3 flex justify-center gap-2">
              <Btn
                small
                onClick={() => {
                  navigator.clipboard?.writeText(qr);
                  onToast('Pairing text copied');
                }}
              >
                <Copy size={12} /> Copy the text
              </Btn>
              <Btn small primary onClick={() => setQr(null)}>
                Done
              </Btn>
            </div>
          </Card>
        )}
        <Card>
          <CardHead title="Paired phones" />
          {d.on && (
            <div className="mt-3 flex flex-wrap gap-2">
              <Input value={pairName} maxLength={40} onChange={(e) => setPairName(e.target.value)} className="!w-44" />
              <Btn
                primary
                busy={busy === 'pair'}
                onClick={async () => {
                  try {
                    const r = await sendJSON<{ text: string }>('POST', '/phone/pair', { name: pairName });
                    setQr(r.text);
                    setReload((x) => x + 1);
                  } catch (e) {
                    onToast(String((e as Error).message));
                  }
                }}
              >
                Pair a phone
              </Btn>
            </div>
          )}
          <div className="mt-3 divide-y divide-slate-100">
            {(d.devices ?? []).length === 0 && (
              <p className="py-2 text-xs text-slate-500">{d.on ? 'No phone yet. Install the app on your phone, then press “Pair a phone”.' : 'Turn phone sync on to pair a phone.'}</p>
            )}
            {(d.devices ?? []).map((p) => (
              <div key={p.id} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <div className="truncate text-xs font-semibold text-slate-900">{p.name}</div>
                  <div className="text-[12px] text-slate-500">
                    Paired {p.added} · last synced {p.seen || 'not yet'}
                  </div>
                </div>
                <button type="button" onClick={() => window.confirm('Stop this phone from syncing?') && act(`f${p.id}`, `/settings/phone/${p.id}/forget`)} className="text-[12px] font-medium text-rose-600 hover:underline">
                  Forget
                </button>
              </div>
            ))}
          </div>
        </Card>
      </div>
      <div className="min-w-0 space-y-5">
        <Card>
          <CardHead title="Phone sync" />
          <p className="mt-3 text-xs text-slate-700">
            {d.on ? (
              <>
                <strong>On.</strong>{' '}
                {d.running
                  ? `Phones on this Wi-Fi can sync${d.hosts?.length ? ` (this laptop is ${d.hosts.join(', ')}, port ${d.port})` : ''}.`
                  : !d.allowed
                    ? 'It starts when you open hisabh with ./run.sh.'
                    : `Waiting: port ${d.port} is busy.`}
              </>
            ) : (
              <>
                <strong>Off.</strong> Nothing on this laptop can be reached from another device.
              </>
            )}
          </p>
          {d.on && d.firewall === 'blocks' && (
            <p className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-900">
              The Mac's firewall is stopping phones from reaching hisabh, so sync on the phone can't find this laptop. Open System
              Settings &gt; Network &gt; Firewall &gt; Options, find Python and choose Allow incoming connections (or turn off
              Block all incoming connections). Then sync again on the phone.
            </p>
          )}
          <div className="mt-3">
            <Btn primary={!d.on} busy={busy === 'switch'} onClick={() => act('switch', '/settings/phone/switch', [['on', d.on ? '0' : '1']])}>
              Turn {d.on ? 'off' : 'on'}
            </Btn>
          </div>
          <p className="mt-3 text-[12px] text-slate-500">
            Paired phones fetch one locked file over your Wi-Fi, encrypted with a key only the phone has. The first time, your Mac may ask to allow incoming connections for Python: allow it.
          </p>
        </Card>
        <Recent recent={d.recent} />
        <Card>
          <CardHead title="Get the app" />
          <p className="mt-2 text-xs text-slate-700">
            On your Android phone, open the releases page and download <strong>hisabh.apk</strong>.{' '}
            <a className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:underline" href="https://github.com/Ankur0310/hisabh/releases/tag/phone-latest" target="_blank" rel="noreferrer">
              Releases <ExternalLink size={11} />
            </a>
          </p>
        </Card>
      </div>
    </div>
  );
};

// ---------------------------------------------------------------- feedback
const FeedbackTab: React.FC<Props> = ({ onToast }) => {
  const { data: d } = useLoad<{ kinds: Record<string, string>; system: string }>(() => getJSON('/feedback'), []);
  const [kind, setKind] = useState('broke');
  const [msg, setMsg] = useState('');
  const [sys, setSys] = useState(true);
  const [out, setOut] = useState<{ title: string; body: string; issue: string; mail: string; whatsapp: string } | null>(null);
  if (!d) return <Spinner />;
  return (
    <Card className="max-w-2xl">
      <CardHead title="Send feedback" sub="Nothing is sent from here: you get a note to send on WhatsApp, GitHub or email, and you see every word first." />
      {out ? (
        <div className="mt-4 space-y-3">
          <Textarea readOnly rows={8} value={`${out.title}\n\n${out.body}`} className="font-mono !text-[12px]" />
          <div className="flex flex-wrap gap-2">
            <a href={out.whatsapp} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700">
              Send on WhatsApp <ExternalLink size={12} />
            </a>
            <a href={out.issue} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
              Open a GitHub issue <ExternalLink size={12} />
            </a>
            {out.mail && (
              <a href={out.mail} className="inline-flex items-center rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">
                Email it
              </a>
            )}
            <Btn
              onClick={() => {
                navigator.clipboard?.writeText(`${out.title}\n\n${out.body}`);
                onToast('Copied');
              }}
            >
              <Copy size={12} /> Copy
            </Btn>
            <Btn onClick={() => setOut(null)}>Edit</Btn>
          </div>
        </div>
      ) : (
        <div className="mt-4 space-y-3">
          <div className="grid grid-cols-2 gap-2">
            {Object.entries(d.kinds).map(([k, label]) => (
              <label key={k} className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2.5 text-xs ${kind === k ? 'border-indigo-500 bg-indigo-50/60' : 'border-slate-200'}`}>
                <input type="radio" checked={kind === k} onChange={() => setKind(k)} className="h-4 w-4 text-indigo-600" />
                {label}
              </label>
            ))}
          </div>
          <Textarea rows={6} value={msg} onChange={(e) => setMsg(e.target.value)} placeholder="What were you doing, what happened, and what did you expect?" />
          <label className="flex items-start gap-2 text-xs text-slate-600">
            <input type="checkbox" checked={sys} onChange={(e) => setSys(e.target.checked)} className="mt-0.5 h-4 w-4 rounded" />
            <span>
              Add the app version and system: <span className="text-slate-400">{d.system}</span>
            </span>
          </label>
          <Btn
            primary
            disabled={!msg.trim()}
            onClick={async () => {
              try {
                setOut(await sendJSON('POST', '/feedback', { kind, message: msg, system: sys, page: '/app' }));
              } catch (e) {
                onToast(String((e as Error).message));
              }
            }}
          >
            Get it ready
          </Btn>
        </div>
      )}
    </Card>
  );
};

export const SettingsView: React.FC<Props & { firstRun?: boolean }> = (props) => {
  const tabs: { id: SettingsTab; label: string }[] = [
    { id: 'general', label: 'General' },
    { id: 'rules', label: 'Rules' },
    { id: 'categories', label: 'Categories' },
    { id: 'phone', label: 'Phone' },
    { id: 'feedback', label: 'Feedback' },
  ];
  return (
    <div className="space-y-5">
      <SubTabs id="settings-tabs" value={props.activeTab} onChange={props.onChangeTab} tabs={tabs} />
      {props.activeTab === 'general' && <GeneralTab {...props} />}
      {props.activeTab === 'rules' && <RulesTab {...props} />}
      {props.activeTab === 'categories' && <CategoriesTab {...props} />}
      {props.activeTab === 'phone' && <PhoneTab {...props} first={props.firstRun} />}
      {props.activeTab === 'feedback' && <FeedbackTab {...props} />}
    </div>
  );
};
