import React, { useMemo, useState } from 'react';
import { motion } from 'motion/react';
import { getJSON, postForm } from '../api/client';
import { useLoad } from '../api/money';
import { BarsChart, Btn, Card, CardHead, dayLabel, Empty, ErrorNote, Field, Input, PALETTE, rs, Spinner, Stat } from '../components/ui';
import { formatINR } from '../utils/format';

interface Flow {
  in: number;
  out: number;
  net: number;
  gain: number;
}
interface InvData {
  items: {
    account: { id: number; name: string };
    invested: number;
    holdings: { id: string; name: string; qty: number; invested: number; current?: number | null }[];
    currency: string;
    note: string;
    as_of: string | null;
    booked?: number;
    cost_held?: number;
  }[];
  flows: {
    empty: boolean;
    platforms: ({ id: number; name: string } & Flow)[];
    rows: ({ label: string; per: Flow[]; partial: boolean } & Flow)[];
    in12: number;
    out12: number;
    net12: number;
    gain12: number;
    avg_net: number;
    streak: number;
    not_flows: unknown[];
  };
  total: number;
  handle: string;
  usPending: number;
  rate: number;
}

export const InvestmentsView: React.FC<{ isMobile: boolean; onToast: (m: string) => void }> = ({ isMobile, onToast }) => {
  const [reload, setReload] = useState(0);
  const { data: d, error } = useLoad<InvData>(() => getJSON('/investments'), [reload]);
  const [platform, setPlatform] = useState<number | 'all'>('all');
  const [months, setMonths] = useState(12);
  const [handle, setHandle] = useState<string | null>(null);
  const [rate, setRate] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const chart = useMemo(() => {
    if (!d || d.flows.empty) return null;
    const rows = d.flows.rows.slice(-months);
    const idx = platform === 'all' ? null : d.flows.platforms.findIndex((p) => p.id === platform);
    const series =
      idx === null
        ? d.flows.platforms.map((p, i) => ({
            name: p.name,
            color: PALETTE[i % PALETTE.length],
            values: rows.map((r) => rs(r.per[i]?.net ?? 0)),
          }))
        : [
            { name: 'Put in', color: PALETTE[0], values: rows.map((r) => rs(r.per[idx]?.in ?? 0)) },
            { name: 'Taken out', color: '#E11D48', values: rows.map((r) => -rs(r.per[idx]?.out ?? 0)) },
          ];
    const line = { name: 'Net added', values: rows.map((r) => rs(idx === null ? r.net : (r.per[idx]?.net ?? 0))) };
    return { labels: rows.map((r) => r.label + (r.partial ? '*' : '')), series, line };
  }, [d, platform, months]);

  if (error) return <ErrorNote text={error} />;
  if (!d) return <Spinner />;
  if (!d.items.length) {
    return (
      <Card>
        <Empty title="No investments yet">Import a broker or platform statement (INDmoney, Zerodha, CoinDCX…) to see what you hold.</Empty>
      </Card>
    );
  }

  const cur = platform === 'all' ? null : d.items.find((i) => i.account.id === platform);
  const totalNow = d.items.reduce((s, i) => s + i.holdings.reduce((a, h) => a + (h.current ?? h.invested), 0), 0);
  const saveUS = async () => {
    setBusy(true);
    try {
      onToast(await postForm('/investments/us', [['handle', handle ?? d.handle], ['rate', rate ?? String(d.rate)]]));
      setReload((r) => r + 1);
    } catch (e) {
      onToast(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-5'}`}>
        <Stat label="Invested (cost)" value={formatINR(rs(d.total))} />
        <Stat label="Holdings value (last report)" value={formatINR(rs(totalNow))} tone={totalNow >= d.total ? 'text-emerald-700' : 'text-rose-600'} />
        {!d.flows.empty && (
          <>
            <Stat label="Put in, 12 months" value={formatINR(rs(d.flows.in12))} />
            <Stat label="Taken out, 12 months" value={formatINR(rs(d.flows.out12))} />
            <Stat label="Investing streak" value={`${d.flows.streak} mo`} sub={`about ${formatINR(rs(d.flows.avg_net))} a month`} />
          </>
        )}
      </div>

      <div className="flex max-w-full items-center gap-1.5 overflow-x-auto pb-1 no-scrollbar">
        {[{ id: 'all' as const, name: 'All platforms' }, ...d.items.map((i) => ({ id: i.account.id, name: i.account.name }))].map((p) => (
          <button
            key={p.id}
            type="button"
            onClick={() => setPlatform(p.id)}
            className={`shrink-0 whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-medium transition-colors ${
              platform === p.id ? 'bg-slate-900 text-white' : 'border border-slate-200 bg-white text-slate-600 hover:bg-slate-50'
            }`}
          >
            {p.name}
          </button>
        ))}
      </div>

      {chart && (
        <Card>
          <CardHead
            title={platform === 'all' ? 'Money added, month by month' : `${cur?.account.name}: in and out`}
            sub="Bars: money from your banks into each platform (out goes below zero). Line: net added. * = month not complete."
            right={
              <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
                {[6, 12, 24].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setMonths(n)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium ${months === n ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500'}`}
                  >
                    {n}m
                  </button>
                ))}
              </div>
            }
          />
          <div className="mt-4">
            <BarsChart labels={chart.labels} series={chart.series} line={chart.line} height={isMobile ? 190 : 230} />
          </div>
        </Card>
      )}

      {platform === 'all' && !d.flows.empty && (
        <Card pad={false}>
          <div className="p-4 sm:p-5">
            <CardHead title="By platform" sub="Everything since your first statement" />
          </div>
          <div className="divide-y divide-slate-100 border-t border-slate-100">
            {d.flows.platforms.map((p, i) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setPlatform(p.id)}
                className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-slate-50 sm:px-5"
              >
                <span className="inline-flex min-w-0 items-center gap-2">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: PALETTE[i % PALETTE.length] }} />
                  <span className="truncate text-xs font-semibold text-slate-900">{p.name}</span>
                </span>
                <span className="shrink-0 text-right">
                  <span className="block font-mono text-xs font-semibold tabular-nums">{formatINR(rs(p.net))}</span>
                  <span className="block text-[12px] text-slate-500">
                    in {formatINR(rs(p.in))} · out {formatINR(rs(p.out))}
                  </span>
                </span>
              </button>
            ))}
          </div>
        </Card>
      )}

      {(cur ? [cur] : d.items).map((it) => (
        <motion.div key={it.account.id} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }}>
          <Card>
            <CardHead
              title={it.account.name}
              sub={`${it.holdings.length} holdings${it.as_of ? ` · report of ${dayLabel(it.as_of)}` : ''}${it.note ? ` · ${it.note}` : ''}`}
              right={<span className="font-mono text-sm font-bold tabular-nums">{formatINR(rs(it.invested))}</span>}
            />
            {(cur || isMobile) && it.holdings.length > 0 && (
              <div className="mt-4 divide-y divide-slate-100">
                {it.holdings.map((h) => {
                  const gain = h.current != null ? h.current - h.invested : null;
                  return (
                    <div key={h.id} className="flex items-center justify-between gap-3 py-2.5">
                      <div className="min-w-0">
                        <div className="truncate text-xs font-semibold text-slate-900">{h.name}</div>
                        <div className="text-[12px] text-slate-500">{h.qty ? `${+h.qty.toFixed(4)} units` : ''}</div>
                      </div>
                      <div className="shrink-0 text-right">
                        <div className="font-mono text-xs font-semibold tabular-nums">{formatINR(rs(h.invested))}</div>
                        {gain !== null && (
                          <div className={`font-mono text-[12px] tabular-nums ${gain >= 0 ? 'text-emerald-700' : 'text-rose-600'}`}>
                            {gain >= 0 ? '+' : '-'}
                            {formatINR(rs(Math.abs(gain)))}
                          </div>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
            {!cur && !isMobile && it.holdings.length > 0 && (
              <button
                type="button"
                onClick={() => setPlatform(it.account.id)}
                className="mt-3 text-xs font-medium text-indigo-600 hover:underline"
              >
                See its {it.holdings.length} holdings
              </button>
            )}
          </Card>
        </motion.div>
      ))}

      {d.handle && (
        <Card>
          <CardHead
            title="US stocks"
            sub={`Money sent abroad to buy US stocks is found by this payee name; values use your ₹ per $ rate.${
              d.usPending ? ` ${d.usPending} bank payment(s) not counted yet.` : ''
            }`}
          />
          <div className={`mt-4 grid gap-3 ${isMobile ? 'grid-cols-1' : 'grid-cols-3'}`}>
            <Field label="Payee name to look for">
              <Input value={handle ?? d.handle} onChange={(e) => setHandle(e.target.value)} />
            </Field>
            <Field label="₹ per $">
              <Input inputMode="decimal" value={rate ?? String(d.rate)} onChange={(e) => setRate(e.target.value)} />
            </Field>
            <div className="flex items-end">
              <Btn primary busy={busy} onClick={saveUS}>
                Update US stocks
              </Btn>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
};
