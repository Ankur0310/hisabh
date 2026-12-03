import React, { useEffect, useMemo, useState } from 'react';
import { Check, Loader2 } from 'lucide-react';
import { Question, ShowIf } from '../api/inbox';
import { postForm } from '../api/client';
import { formatINR } from '../utils/format';

/** One Inbox question: its rows and its answer form, posted to the handler the question names. */
export const QuestionForm: React.FC<{
  q: Question;
  isMobile: boolean;
  onSaved: (message: string) => void;
  onError: (message: string) => void;
}> = ({ q, isMobile, onSaved, onError }) => {
  const f = q.form;
  const [radio, setRadio] = useState<string>(f.radios?.default ?? '');
  const [selects, setSelects] = useState<Record<string, string>>({});
  const [texts, setTexts] = useState<Record<string, string>>(() =>
    Object.fromEntries(f.texts.map((t) => [t.name, t.value ?? '']))
  );
  const [checks, setChecks] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(f.checks.map((c) => [`${c.name}=${c.value}`, c.checked]))
  );
  const [ticked, setTicked] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(q.rows.map((r) => [r.id, !!f.tick?.checked]))
  );
  const [showMore, setShowMore] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    // a new question: start clean
    setRadio(f.radios?.default ?? '');
    setSelects({});
    setShowMore(false);
  }, [q.id, f.radios?.default]);

  const values: Record<string, string> = useMemo(
    () => ({ ...selects, ...texts, ...(f.radios ? { [f.radios.name]: radio } : {}) }),
    [selects, texts, radio, f.radios]
  );
  const shown = (s?: ShowIf) =>
    !s ||
    (s.equals !== undefined ? values[s.field] === s.equals : (values[s.field] ?? '').startsWith(s.prefix ?? ''));

  // Picking from "Something else" chooses that radio answer
  const onSelect = (name: string, v: string) => {
    setSelects((p) => ({ ...p, [name]: v }));
    const dep = f.selects.find((s) => s.name === name)?.showIf;
    if (dep?.equals && f.radios?.name === dep.field) setRadio(dep.equals);
  };

  const submit = async (btn?: { label?: string; name?: string; value?: string; skipChecks?: boolean }, guess = false) => {
    const fields: [string, string][] = [];
    for (const [k, v] of Object.entries(f.hidden)) {
      if (Array.isArray(v)) v.forEach((x) => fields.push([k, x]));
      else if (k !== f.tick?.scopeField) fields.push([k, v]);
    }
    if (f.tick) {
      const ids = q.rows.filter((r) => ticked[r.id]).map((r) => r.id);
      ids.forEach((id) => fields.push([f.tick!.name, id]));
      if (f.tick.scopeField) fields.push([f.tick.scopeField, ids.length ? 'ticked' : 'all']);
      if (!f.tick.scopeField && !ids.length) return onError('Tick at least one line.');
    }
    if (guess && f.guess) fields.push([f.guess.name, f.guess.value]);
    if (!guess) {
      if (f.radios) {
        if (!radio && !btn?.name) return onError('Pick an answer first.');
        if (radio) fields.push([f.radios.name, radio]);
      }
      for (const s of f.selects) {
        if (!shown(s.showIf)) continue;
        const v = selects[s.name] ?? '';
        if (s.required && !v && !btn?.skipChecks) return onError('Choose an answer from the list first.');
        if (v) fields.push([s.name, v]);
        if (s.labelField) {
          const label = s.groups.flatMap((g) => g.options).find((o) => o.value === v)?.label ?? '';
          const i = fields.findIndex(([k]) => k === s.labelField);
          if (i >= 0) fields.splice(i, 1);
          fields.push([s.labelField, label]);
        }
      }
      for (const t of f.texts) {
        if (!shown(t.showIf)) continue;
        if (t.required && !texts[t.name]?.trim()) return onError(`Fill in “${t.label}”.`);
        fields.push([t.name, texts[t.name] ?? '']);
      }
    }
    if (!btn?.skipChecks) {
      for (const c of f.checks) if (checks[`${c.name}=${c.value}`]) fields.push([c.name, c.value]);
    }
    if (btn?.name) fields.push([btn.name, btn.value ?? '']);
    setBusy(guess ? 'guess' : btn?.label ?? 'save');
    try {
      onSaved(await postForm(f.action, fields));
    } catch (e) {
      onError(String((e as Error).message));
    } finally {
      setBusy(null);
    }
  };

  const visibleOptions = f.radios?.options.filter((o) => showMore || !o.more) ?? [];
  const hiddenCount = (f.radios?.options.length ?? 0) - visibleOptions.length;
  const buttons = f.buttons ?? [{ label: 'Save answer', primary: true }];

  return (
    <div className="space-y-4">
      {q.rows.length > 0 && (
        <div className="overflow-hidden rounded-xl border border-slate-200">
          <div className="max-h-72 divide-y divide-slate-100 overflow-y-auto thin-scrollbar">
            {q.rows.map((r) => (
              <label
                key={r.id}
                className={`flex items-start justify-between gap-3 p-3 ${f.tick ? 'cursor-pointer hover:bg-slate-50' : ''}`}
              >
                <div className="flex min-w-0 items-start gap-2.5">
                  {f.tick && (
                    <input
                      type="checkbox"
                      checked={!!ticked[r.id]}
                      onChange={(e) => setTicked((p) => ({ ...p, [r.id]: e.target.checked }))}
                      className="mt-0.5 h-4 w-4 shrink-0 rounded border-slate-300 text-indigo-600"
                    />
                  )}
                  <div className="min-w-0">
                    <div className="break-words font-mono text-[11px] text-slate-800">{r.text}</div>
                    <div className="mt-0.5 text-[11px] text-slate-500">
                      {r.date}
                      {r.account && !isMobile ? ` · ${r.account}` : ''}
                    </div>
                  </div>
                </div>
                <span
                  className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${
                    r.amount > 0 ? 'text-emerald-700' : 'text-slate-900'
                  }`}
                >
                  {r.amount > 0 ? '+' : '-'}
                  {formatINR(Math.abs(r.amount), { decimals: 2 })}
                </span>
              </label>
            ))}
          </div>
          {f.tick?.scopeField && (
            <div className="border-t border-slate-100 bg-slate-50/60 px-3 py-2 text-[11px] text-slate-500">
              The answer covers every row, or only the ones you tick.
            </div>
          )}
        </div>
      )}

      {q.people && (
        <div className="space-y-3">
          {q.people.map((p) => (
            <div key={p.key} className="rounded-xl border border-slate-200 p-3">
              <label className="flex items-center gap-2 text-sm font-semibold text-slate-900">
                <input
                  type="checkbox"
                  checked={!!checks[`keys=${p.key}`]}
                  onChange={(e) => setChecks((c) => ({ ...c, [`keys=${p.key}`]: e.target.checked }))}
                  className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                />
                {p.name}
              </label>
              {p.lines.length > 0 && (
                <div className="mt-2 divide-y divide-slate-100">
                  {p.lines.map((l, i) => (
                    <div key={i} className="flex items-start justify-between gap-3 py-1.5">
                      <div className="min-w-0">
                        <div className="break-words font-mono text-[11px] text-slate-700">{l.text}</div>
                        <div className="text-[11px] text-slate-500">
                          {l.date} · {l.side}
                        </div>
                      </div>
                      <span className="shrink-0 font-mono text-[11px] font-semibold tabular-nums">
                        {formatINR(l.amount, { decimals: 2, showPlus: true })}
                      </span>
                    </div>
                  ))}
                  {p.more > 0 && <div className="pt-1.5 text-[11px] text-slate-500">and {p.more} more</div>}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {q.note && <p className="text-xs text-slate-500">{q.note}</p>}
      {q.paymentNote && (
        <p className="text-xs text-slate-700">
          The note on the payment says <strong>“{q.paymentNote}”</strong>{' '}
          <span className="text-slate-500">(banks cut notes short)</span>
        </p>
      )}

      {f.guess && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/60 p-3.5">
          <div className="min-w-0">
            <div className="text-[11px] font-medium text-emerald-800">{f.guess.hint ?? 'Best guess'}</div>
            <div className="text-sm font-semibold text-slate-900">{f.guess.label}</div>
          </div>
          <button
            type="button"
            disabled={!!busy}
            onClick={() => submit(undefined, true)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {busy === 'guess' ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
            Yes, that's it
          </button>
        </div>
      )}

      {f.radios && (
        <fieldset className="space-y-1.5">
          <legend className="mb-1.5 text-xs font-semibold text-slate-700">{f.radios.label}</legend>
          {visibleOptions.map((o) => (
            <label
              key={o.value}
              className={`flex cursor-pointer items-start gap-2.5 rounded-xl border px-3 py-2.5 text-xs transition-colors ${
                radio === o.value ? 'border-indigo-500 bg-indigo-50/60' : 'border-slate-200 hover:bg-slate-50'
              }`}
            >
              <input
                type="radio"
                name={`r-${q.id}`}
                checked={radio === o.value}
                onChange={() => setRadio(o.value)}
                className="mt-0.5 h-4 w-4 shrink-0 text-indigo-600"
              />
              <span className="text-slate-800">
                {o.label}
                {o.hint && <span className="ml-1.5 text-[11px] text-emerald-700">({o.hint})</span>}
              </span>
            </label>
          ))}
          {hiddenCount > 0 && (
            <button
              type="button"
              onClick={() => setShowMore(true)}
              className="text-xs font-medium text-indigo-600 hover:underline"
            >
              Show {hiddenCount} weaker match{hiddenCount === 1 ? '' : 'es'}
            </button>
          )}
        </fieldset>
      )}

      {f.selects.filter((s) => shown(s.showIf)).map((s) => (
        <label key={s.name} className="block">
          <span className="mb-1.5 block text-xs font-semibold text-slate-700">{s.label}</span>
          <select
            value={selects[s.name] ?? ''}
            onChange={(e) => onSelect(s.name, e.target.value)}
            className="w-full min-w-0 rounded-xl border border-slate-200 bg-white px-3 py-2 text-base text-slate-800 md:text-xs"
          >
            <option value="">{s.placeholder ?? 'Choose…'}</option>
            {s.groups.map((g) => (
              <optgroup key={g.label} label={g.label}>
                {g.options.map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
        </label>
      ))}

      {f.texts.filter((t) => shown(t.showIf)).map((t) => (
        <label key={t.name} className="block">
          <span className="mb-1.5 block text-xs font-semibold text-slate-700">{t.label}</span>
          <input
            type="text"
            value={texts[t.name] ?? ''}
            placeholder={t.placeholder}
            maxLength={60}
            onChange={(e) => setTexts((p) => ({ ...p, [t.name]: e.target.value }))}
            className="w-full rounded-xl border border-slate-200 px-3 py-2 text-base text-slate-900 focus:border-indigo-500 focus:outline-none md:text-xs"
          />
        </label>
      ))}

      {f.checks.filter((c) => c.name !== 'keys').map((c) => (
        <label key={`${c.name}=${c.value}`} className="flex cursor-pointer items-start gap-2.5 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={!!checks[`${c.name}=${c.value}`]}
            onChange={(e) => setChecks((p) => ({ ...p, [`${c.name}=${c.value}`]: e.target.checked }))}
            className="mt-0.5 h-4 w-4 shrink-0 rounded border-slate-300 text-indigo-600"
          />
          <span>{c.label}</span>
        </label>
      ))}

      <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
        {buttons.map((b) => (
          <button
            key={b.label}
            type="button"
            disabled={!!busy}
            onClick={() => submit(b)}
            className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold transition-colors disabled:opacity-60 ${
              b.primary
                ? 'bg-indigo-600 text-white hover:bg-indigo-700'
                : 'border border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
            }`}
          >
            {busy === b.label && <Loader2 size={14} className="animate-spin" />}
            {b.label}
          </button>
        ))}
      </div>
    </div>
  );
};
