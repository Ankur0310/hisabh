import React, { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import {
  ArrowLeft,
  Check,
  ChevronRight,
  Cpu,
  HelpCircle,
  SkipForward,
  Sparkles,
} from 'lucide-react';
import { InboxBucketId, InboxQuestionItem } from '../types/finance';
import { formatINR } from '../utils/format';

interface InboxViewProps {
  isMobile: boolean;
  items: InboxQuestionItem[];
  activeBucket: InboxBucketId;
  unresolvedTotalCount: number;
  onChangeBucket: (bucket: InboxBucketId) => void;
  onResolveItem: (id: string, answer: string, rememberRule: boolean) => void;
  onSkipItem: (id: string) => void;
  onOpenSettingsAI: () => void;
}

const BUCKET_META: {
  id: InboxBucketId;
  title: string;
  subtitle: string;
  amountLabel: string;
}[] = [
  {
    id: 'where',
    title: 'Where money went or came from',
    subtitle: 'Other side of transfers & SIPs',
    amountLabel: '₹22,30,000',
  },
  {
    id: 'payees',
    title: 'Payees to categorize',
    subtitle: 'Shops & merchants to sort',
    amountLabel: '₹7,14,852',
  },
  {
    id: 'repeat',
    title: 'Payments that repeat',
    subtitle: 'Recurring monthly cadence',
    amountLabel: '₹48,000',
  },
  {
    id: 'friends',
    title: 'Money from friends',
    subtitle: 'Reimbursements & split shares',
    amountLabel: '₹12,000',
  },
];

export const InboxView: React.FC<InboxViewProps> = ({
  isMobile,
  items,
  activeBucket,
  unresolvedTotalCount,
  onChangeBucket,
  onResolveItem,
  onSkipItem,
  onOpenSettingsAI,
}) => {
  const [subTab, setSubTab] = useState<'questions' | 'local-ai'>('questions');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mobileDrillOpen, setMobileDrillOpen] = useState(false);
  const [rememberRule, setRememberRule] = useState(true);
  const [applyMode, setApplyMode] = useState<'all' | 'ticked'>('all');
  const [checkedRowIds, setCheckedRowIds] = useState<Record<string, boolean>>({});
  const [chosenAnswer, setChosenAnswer] = useState<string>('');
  const [ollamaModel, setOllamaModel] = useState('qwen2.5:7b');
  const [autoThreshold, setAutoThreshold] = useState('0.85');
  const [aiStatus, setAiStatus] = useState<'offline' | 'checking' | 'ready'>('offline');

  const bucketItems = items.filter((i) => i.bucket === activeBucket);
  const activeItem =
    bucketItems.find((i) => i.id === selectedId) ?? bucketItems[0] ?? null;

  useEffect(() => {
    if (activeItem) {
      setChosenAnswer(activeItem.suggestedAnswer);
      setCheckedRowIds({});
      setApplyMode('all');
    }
  }, [activeItem?.id]);

  // Keyboard shortcuts J / K / Y on desktop
  useEffect(() => {
    if (isMobile || subTab !== 'questions') return;
    const handler = (e: KeyboardEvent) => {
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLSelectElement ||
        e.target instanceof HTMLTextAreaElement
      ) {
        return;
      }
      if (!activeItem || bucketItems.length === 0) return;
      const idx = bucketItems.findIndex((x) => x.id === activeItem.id);
      if (e.key.toLowerCase() === 'j') {
        const next = bucketItems[(idx + 1) % bucketItems.length];
        setSelectedId(next.id);
      } else if (e.key.toLowerCase() === 'k') {
        const prev = bucketItems[(idx - 1 + bucketItems.length) % bucketItems.length];
        setSelectedId(prev.id);
      } else if (e.key.toLowerCase() === 'y' && chosenAnswer) {
        onResolveItem(activeItem.id, chosenAnswer, rememberRule);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [activeItem, bucketItems, chosenAnswer, isMobile, onResolveItem, rememberRule, subTab]);

  const bucketCounts: Record<InboxBucketId, number> = {
    where: items.filter((i) => i.bucket === 'where').length,
    payees: Math.max(
      items.filter((i) => i.bucket === 'payees').length,
      unresolvedTotalCount -
        items.filter((i) => i.bucket !== 'payees').length
    ),
    repeat: items.filter((i) => i.bucket === 'repeat').length,
    friends: items.filter((i) => i.bucket === 'friends').length,
  };

  return (
    <div className="space-y-5">
      {/* Top Sub-nav */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          <button
            type="button"
            onClick={() => setSubTab('questions')}
            className={`relative rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              subTab === 'questions' ? 'text-white' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {subTab === 'questions' && (
              <motion.span
                layoutId="inbox-subtab-pill"
                transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                className="absolute inset-0 rounded-lg bg-slate-900"
              />
            )}
            <span className="relative z-10">Questions ({unresolvedTotalCount})</span>
          </button>
          <button
            type="button"
            onClick={() => setSubTab('local-ai')}
            className={`relative inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              subTab === 'local-ai' ? 'text-white' : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            {subTab === 'local-ai' && (
              <motion.span
                layoutId="inbox-subtab-pill"
                transition={{ type: 'spring', stiffness: 450, damping: 34 }}
                className="absolute inset-0 rounded-lg bg-slate-900"
              />
            )}
            <Cpu size={13} className="relative z-10" />
            <span className="relative z-10">Local AI</span>
          </button>
        </div>

        <span className="text-xs text-slate-500">
          One answer settles matching rows · rules stay on your device
        </span>
      </div>

      {subTab === 'local-ai' ? (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-2xl">
              <div className="flex items-center gap-2">
                <Sparkles size={16} className="text-indigo-600" />
                <h2 className="font-display text-lg font-semibold text-slate-900">
                  Teach your Local AI (Ollama)
                </h2>
              </div>
              <p className="mt-1 text-sm text-slate-600">
                Runs privately on <span className="font-mono text-xs">127.0.0.1:11434</span> using{' '}
                <span className="font-mono text-xs">{ollamaModel}</span>. Your statements never leave your laptop.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setAiStatus('checking');
                setTimeout(() => setAiStatus('ready'), 550);
              }}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 whitespace-nowrap"
            >
              {aiStatus === 'checking'
                ? 'Checking Ollama…'
                : aiStatus === 'ready'
                ? 'Ollama connected'
                : 'Check local connection'}
            </button>
          </div>

          {aiStatus === 'offline' ? (
            <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-amber-900">
              <div className="font-semibold">Ollama isn&apos;t running yet on this laptop</div>
              <p className="mt-1 text-amber-800">
                Start the Ollama desktop app or run <span className="rounded bg-amber-100 px-1.5 py-0.5 font-mono">ollama pull {ollamaModel}</span> in your terminal, then click Check local connection. Until then, deterministic rules handle known merchants automatically.
              </p>
            </div>
          ) : (
            <div className="mt-5 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4 text-xs text-emerald-900">
              <div className="font-semibold">Local model ready · {ollamaModel}</div>
              <p className="mt-1 text-emerald-800">
                Suggestions above {Math.round(Number(autoThreshold) * 100)}% certainty can be applied automatically; uncertain lines wait in Inbox.
              </p>
            </div>
          )}

          <div className={`mt-6 grid gap-4 ${isMobile ? 'grid-cols-1' : 'grid-cols-2'}`}>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">
                Local model name
              </label>
              <input
                type="text"
                value={ollamaModel}
                onChange={(e) => setOllamaModel(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1.5 block text-xs font-medium text-slate-700">
                Auto-tag confidence threshold (0.50 – 0.99)
              </label>
              <input
                type="text"
                value={autoThreshold}
                onChange={(e) => setAutoThreshold(e.target.value)}
                className="w-full rounded-xl border border-slate-200 px-3 py-2 font-mono text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
            <button
              type="button"
              onClick={onOpenSettingsAI}
              className="text-xs font-medium text-indigo-600 hover:text-indigo-700"
            >
              Manage all 246 saved rules →
            </button>
            <button
              type="button"
              onClick={() => setSubTab('questions')}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              Back to Questions
            </button>
          </div>
        </section>
      ) : (
        <>
          {/* Friendly guidance bar */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200/80 bg-amber-50/70 px-4 py-2.5 text-xs text-amber-900">
            <span>
              Local AI isn&apos;t connected right now, so uncertain lines appear here for review.
            </span>
            <button
              type="button"
              onClick={() => setSubTab('local-ai')}
              className="font-semibold text-amber-950 underline underline-offset-2 hover:text-indigo-700 whitespace-nowrap"
            >
              Set up Local AI
            </button>
          </div>

          {/* 4 Bucket Selector Cards */}
          <div className={`grid gap-3 ${isMobile ? 'grid-cols-2' : 'grid-cols-2 lg:grid-cols-4'}`}>
            {BUCKET_META.map((b) => {
              const active = activeBucket === b.id;
              return (
                <button
                  key={b.id}
                  type="button"
                  onClick={() => {
                    onChangeBucket(b.id);
                    setSelectedId(null);
                    setMobileDrillOpen(false);
                  }}
                  className={`rounded-2xl border p-3.5 text-left transition-colors ${
                    active
                      ? 'border-indigo-600 bg-indigo-50/50 ring-1 ring-indigo-600/20'
                      : 'border-slate-200 bg-white hover:border-slate-300'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-800 leading-snug">
                      {b.title}
                    </span>
                    <span
                      className={`font-mono text-xs font-semibold tabular-nums shrink-0 ${
                        active ? 'text-indigo-700' : 'text-amber-700'
                      }`}
                    >
                      {bucketCounts[b.id]}
                    </span>
                  </div>
                  <div className="mt-2 font-mono text-sm font-bold text-slate-900 tabular-nums">
                    {b.amountLabel}
                  </div>
                  {!isMobile && (
                    <div className="mt-1 text-[11px] text-slate-500 truncate">{b.subtitle}</div>
                  )}
                </button>
              );
            })}
          </div>

          {/* Master-Detail on Desktop / Drill-Down on Mobile */}
          {bucketItems.length === 0 ? (
            <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center">
              <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-emerald-50 text-emerald-600">
                <Check size={18} />
              </div>
              <h3 className="mt-3 font-display text-base font-semibold text-slate-900">
                All caught up in this queue
              </h3>
              <p className="mt-1 text-xs text-slate-500">
                Every item here has been sorted and saved to your rules.
              </p>
            </div>
          ) : (
            <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-12'}`}>
              {/* Queue List (Hidden on mobile when drilled into a question) */}
              {(!isMobile || !mobileDrillOpen) && (
                <div className={`space-y-2 ${isMobile ? '' : 'lg:col-span-4'}`}>
                  <div className="flex items-center justify-between px-1 text-xs text-slate-500">
                    <span className="font-medium text-slate-700">
                      Queue ({bucketItems.length} groups)
                    </span>
                    {!isMobile && <span className="font-mono text-[11px]">J / K navigate</span>}
                  </div>
                  <div className="divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-200 bg-white">
                    {bucketItems.map((item) => {
                      const isSel = activeItem?.id === item.id;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            setSelectedId(item.id);
                            if (isMobile) setMobileDrillOpen(true);
                          }}
                          className={`flex w-full items-center justify-between gap-3 p-3.5 text-left transition-colors ${
                            isSel && !isMobile ? 'bg-indigo-50/70' : 'hover:bg-slate-50'
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-xs font-semibold text-slate-900">
                              {item.displayTitle}
                            </div>
                            <div className="mt-0.5 truncate text-[11px] text-slate-500">
                              {item.dateRange} · {item.rowCount}{' '}
                              {item.rowCount === 1 ? 'row' : 'rows'}
                            </div>
                            <div className="mt-0.5 truncate font-mono text-[10px] text-slate-400">
                              {item.payeeCode}
                            </div>
                          </div>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <span className="font-mono text-xs font-semibold text-slate-900 tabular-nums">
                              {formatINR(item.totalAmount)}
                            </span>
                            {isMobile && <ChevronRight size={14} className="text-slate-400" />}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Active Question Card */}
              {(!isMobile || mobileDrillOpen) && activeItem && (
                <div className={isMobile ? '' : 'lg:col-span-8'}>
                  <AnimatePresence mode="wait">
                    <motion.section
                      key={activeItem.id}
                      initial={{ opacity: 0, x: 12 }}
                      animate={{ opacity: 1, x: 0 }}
                      exit={{ opacity: 0, x: -12 }}
                      transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
                      className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6"
                    >
                    {isMobile && (
                      <button
                        type="button"
                        onClick={() => setMobileDrillOpen(false)}
                        className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600"
                      >
                        <ArrowLeft size={14} /> Back to queue
                      </button>
                    )}

                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1.5 font-medium text-amber-800">
                        <HelpCircle size={13} />
                        {activeItem.promptLabel}
                      </span>
                      {activeItem.confidence && (
                        <span className="font-mono text-[11px] text-emerald-700">
                          Best guess · {activeItem.confidence}% match
                        </span>
                      )}
                    </div>

                    <h2 className="mt-2 font-display text-lg font-semibold leading-snug text-slate-900 sm:text-xl">
                      <span className="font-mono tabular-nums">
                        {formatINR(activeItem.totalAmount)}
                      </span>{' '}
                      {activeItem.direction === 'in' ? 'came into' : 'left'}{' '}
                      {activeItem.accountName} across {activeItem.rowCount}{' '}
                      {activeItem.rowCount === 1 ? 'line' : 'lines'} ({activeItem.displayTitle})
                    </h2>

                    {/* Matching rows table on desktop / compact cards on mobile */}
                    <div className="mt-4 overflow-hidden rounded-xl border border-slate-200">
                      {isMobile ? (
                        <div className="divide-y divide-slate-100">
                          {activeItem.rows.map((r) => (
                            <label
                              key={r.id}
                              className="flex cursor-pointer items-center justify-between gap-3 p-3 hover:bg-slate-50"
                            >
                              <div className="flex items-start gap-2.5 min-w-0">
                                <input
                                  type="checkbox"
                                  checked={!!checkedRowIds[r.id]}
                                  onChange={(e) =>
                                    setCheckedRowIds((prev) => ({
                                      ...prev,
                                      [r.id]: e.target.checked,
                                    }))
                                  }
                                  className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600"
                                />
                                <div className="min-w-0">
                                  <div className="truncate font-mono text-[11px] text-slate-800">
                                    {r.statementText}
                                  </div>
                                  <div className="text-[11px] text-slate-400">
                                    {r.date} · {r.account}
                                  </div>
                                </div>
                              </div>
                              <span
                                className={`font-mono text-xs font-semibold tabular-nums shrink-0 ${
                                  r.direction === 'in' ? 'text-emerald-700' : 'text-slate-900'
                                }`}
                              >
                                {r.direction === 'in' ? '+' : '-'}
                                {formatINR(r.amount)}
                              </span>
                            </label>
                          ))}
                        </div>
                      ) : (
                        <table className="w-full text-left text-xs">
                          <thead className="bg-slate-50 text-slate-500">
                            <tr>
                              <th className="w-9 px-3 py-2.5" />
                              <th className="px-3 py-2.5 font-medium">Date</th>
                              <th className="px-3 py-2.5 font-medium">Account</th>
                              <th className="px-3 py-2.5 font-medium">Statement narration</th>
                              <th className="px-3 py-2.5 text-right font-medium">Amount</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {activeItem.rows.map((r) => (
                              <tr key={r.id} className="hover:bg-slate-50/70">
                                <td className="px-3 py-2.5">
                                  <input
                                    type="checkbox"
                                    checked={!!checkedRowIds[r.id]}
                                    onChange={(e) =>
                                      setCheckedRowIds((prev) => ({
                                        ...prev,
                                        [r.id]: e.target.checked,
                                      }))
                                    }
                                    className="h-4 w-4 rounded border-slate-300 text-indigo-600"
                                  />
                                </td>
                                <td className="px-3 py-2.5 text-slate-600 whitespace-nowrap">
                                  {r.date}
                                </td>
                                <td className="px-3 py-2.5 text-slate-700 whitespace-nowrap">
                                  {r.account}
                                </td>
                                <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600">
                                  {r.statementText}
                                </td>
                                <td
                                  className={`px-3 py-2.5 text-right font-mono font-semibold tabular-nums whitespace-nowrap ${
                                    r.direction === 'in' ? 'text-emerald-700' : 'text-slate-900'
                                  }`}
                                >
                                  {r.direction === 'in' ? '+' : '-'}
                                  {formatINR(r.amount, { decimals: 2 })}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                    </div>

                    {/* Answer controls */}
                    <div className="mt-5 space-y-3">
                      <label className="block text-xs font-medium text-slate-700">
                        Choose how to classify this
                      </label>
                      <div className={`flex gap-2.5 ${isMobile ? 'flex-col' : 'flex-row'}`}>
                        <select
                          value={chosenAnswer}
                          onChange={(e) => setChosenAnswer(e.target.value)}
                          className="flex-1 rounded-xl border border-slate-300 bg-white px-3.5 py-2.5 text-sm text-slate-900 focus:border-indigo-600 focus:outline-none"
                        >
                          {activeItem.options.map((opt) => (
                            <option key={opt} value={opt}>
                              {opt}
                            </option>
                          ))}
                        </select>
                        <button
                          type="button"
                          onClick={() => onResolveItem(activeItem.id, chosenAnswer, rememberRule)}
                          className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-indigo-600 px-5 py-2.5 text-xs font-semibold text-white hover:bg-indigo-700 whitespace-nowrap"
                        >
                          <Check size={14} /> Save answer
                        </button>
                      </div>

                      <div className="flex flex-wrap items-center gap-4 pt-1 text-xs text-slate-600">
                        <label className="inline-flex cursor-pointer items-center gap-1.5">
                          <input
                            type="radio"
                            checked={applyMode === 'all'}
                            onChange={() => setApplyMode('all')}
                            className="text-indigo-600"
                          />
                          All {activeItem.rowCount} rows
                        </label>
                        <label className="inline-flex cursor-pointer items-center gap-1.5">
                          <input
                            type="radio"
                            checked={applyMode === 'ticked'}
                            onChange={() => setApplyMode('ticked')}
                            className="text-indigo-600"
                          />
                          Only ticked rows
                        </label>
                        <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-800">
                          <input
                            type="checkbox"
                            checked={rememberRule}
                            onChange={(e) => setRememberRule(e.target.checked)}
                            className="rounded text-indigo-600"
                          />
                          Remember for this payee
                        </label>
                      </div>

                      <div className="flex items-center justify-between border-t border-slate-100 pt-3">
                        <button
                          type="button"
                          onClick={() => onSkipItem(activeItem.id)}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
                        >
                          <SkipForward size={13} /> Skip for now
                        </button>
                        {!isMobile && (
                          <span className="text-[11px] text-slate-400">
                            Tip: Press <kbd className="rounded border border-slate-200 px-1.5 py-0.5 font-mono text-slate-600">Y</kbd> to accept suggestion
                          </span>
                        )}
                      </div>
                    </div>
                  </motion.section>
                  </AnimatePresence>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
};
