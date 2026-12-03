import React, { useState } from 'react';
import { ArrowLeft, Check, ChevronRight, Scissors, UserPlus } from 'lucide-react';
import { PersonItem } from '../types/finance';
import { formatINR } from '../utils/format';

interface PeopleViewProps {
  isMobile: boolean;
  people: PersonItem[];
  onRenamePerson: (id: string, name: string) => void;
  onSettlePerson: (id: string) => void;
}

export const PeopleView: React.FC<PeopleViewProps> = ({
  isMobile,
  people,
  onRenamePerson,
  onSettlePerson,
}) => {
  const [subTab, setSubTab] = useState<'balances' | 'shares'>('balances');
  const [selectedId, setSelectedId] = useState<string>(people[0]?.id ?? 'sunita');
  const [mobileDetailOpen, setMobileDetailOpen] = useState(false);
  const [editName, setEditName] = useState('');
  const [matchedShare, setMatchedShare] = useState(false);

  const activePerson = people.find((p) => p.id === selectedId) ?? people[0];
  const totalOwed = people.reduce((sum, p) => sum + (p.balance > 0 ? p.balance : 0), 0);

  return (
    <div className="space-y-5">
      {/* Top Sub-nav */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          <button
            type="button"
            onClick={() => setSubTab('balances')}
            className={`rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              subTab === 'balances'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            People balances
          </button>
          <button
            type="button"
            onClick={() => setSubTab('shares')}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition-colors whitespace-nowrap ${
              subTab === 'shares'
                ? 'bg-slate-900 text-white'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Scissors size={13} /> Friend shares
          </button>
        </div>

        <div className="text-xs text-slate-600">
          Friends owe you{' '}
          <span className="font-mono font-semibold text-emerald-700 tabular-nums">
            {formatINR(totalOwed)}
          </span>
        </div>
      </div>

      {subTab === 'shares' ? (
        <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="font-display text-base font-semibold text-slate-900">
                Bill splits waiting for share matching
              </h2>
              <p className="mt-0.5 text-xs text-slate-500">
                Cleanly matches incoming UPI repayments from friends against big group bills so your actual spend isn&apos;t overstated.
              </p>
            </div>
          </div>

          <div className="mt-5 rounded-xl border border-slate-200 bg-slate-50/50 p-4 sm:p-5">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="text-xs text-slate-500">12 Nov 2026 · HDFC credit card</div>
                <h3 className="mt-0.5 font-display text-base font-semibold text-slate-900">
                  Toit Brewpub Indiranagar
                </h3>
                <div className="mt-1 text-xs text-slate-600">
                  Total bill <span className="font-mono font-semibold">{formatINR(16000)}</span>{' '}
                  · Split evenly 4 ways ({formatINR(4000)} each)
                </div>
              </div>
              <div className="text-right">
                <div className="text-[11px] text-slate-500">Your net spend</div>
                <div className="font-mono text-lg font-bold text-slate-900 tabular-nums">
                  {matchedShare ? formatINR(4000) : formatINR(16000)}
                </div>
              </div>
            </div>

            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 pt-3.5">
              <div className="text-xs text-slate-700">
                Detected credit: <span className="font-semibold">Rohit Verma</span> sent{' '}
                <span className="font-mono font-semibold text-emerald-700">+{formatINR(4000)}</span>{' '}
                on 13 Nov 2026 (within 48 hrs)
              </div>
              <button
                type="button"
                onClick={() => setMatchedShare((m) => !m)}
                className={`inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-semibold transition-colors whitespace-nowrap ${
                  matchedShare
                    ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                    : 'bg-indigo-600 text-white hover:bg-indigo-700'
                }`}
              >
                <Check size={14} />
                {matchedShare ? 'Matched to Rohit Verma' : 'Match Rohit’s ₹4,000 share'}
              </button>
            </div>
          </div>
        </section>
      ) : (
        <div className={`grid gap-6 ${isMobile ? 'grid-cols-1' : 'grid-cols-1 lg:grid-cols-12'}`}>
          {(!isMobile || !mobileDetailOpen) && (
            <div className={`space-y-2.5 ${isMobile ? '' : 'lg:col-span-4'}`}>
              {people.map((person) => {
                const isSel = activePerson?.id === person.id && !isMobile;
                return (
                  <button
                    key={person.id}
                    type="button"
                    onClick={() => {
                      setSelectedId(person.id);
                      setEditName(person.name);
                      if (isMobile) setMobileDetailOpen(true);
                    }}
                    className={`flex w-full items-center justify-between gap-3 rounded-2xl border p-4 text-left transition-colors ${
                      isSel
                        ? 'border-indigo-600 bg-indigo-50/60'
                        : 'border-slate-200 bg-white hover:border-slate-300'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-indigo-100 font-display text-xs font-bold text-indigo-700">
                        {person.initials}
                      </span>
                      <div className="min-w-0">
                        <div className="truncate text-sm font-semibold text-slate-900">
                          {person.name}
                        </div>
                        <div className="truncate text-xs text-slate-500">{person.statusText}</div>
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {person.balance === 0 ? (
                        <span className="text-xs font-medium text-slate-400">settled</span>
                      ) : (
                        <span
                          className={`font-mono text-sm font-semibold tabular-nums ${
                            person.balance > 0 ? 'text-emerald-700' : 'text-slate-900'
                          }`}
                        >
                          {formatINR(Math.abs(person.balance))}
                        </span>
                      )}
                      {isMobile && <ChevronRight size={15} className="text-slate-400" />}
                    </div>
                  </button>
                );
              })}
            </div>
          )}

          {(!isMobile || mobileDetailOpen) && activePerson && (
            <div className={isMobile ? '' : 'lg:col-span-8'}>
              <section className="rounded-2xl border border-slate-200 bg-white p-5 sm:p-6">
                {isMobile && (
                  <button
                    type="button"
                    onClick={() => setMobileDetailOpen(false)}
                    className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600"
                  >
                    <ArrowLeft size={14} /> All people
                  </button>
                )}

                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <h2 className="font-display text-xl font-semibold text-slate-900">
                      {activePerson.balance > 0
                        ? `${activePerson.name} owes you ${formatINR(activePerson.balance)}`
                        : activePerson.balance < 0
                        ? `${activePerson.name} paid back ${formatINR(Math.abs(activePerson.balance))} extra`
                        : `${activePerson.name} is all square`}
                    </h2>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {activePerson.openItems} open items · seen as{' '}
                      <span className="font-mono text-slate-700">
                        {activePerson.aliases.join(' · ')}
                      </span>
                    </p>
                  </div>

                  {activePerson.balance > 0 && (
                    <button
                      type="button"
                      onClick={() => onSettlePerson(activePerson.id)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-100 whitespace-nowrap"
                    >
                      <Check size={14} /> Mark settled
                    </button>
                  )}
                </div>

                {/* Inline Rename Control */}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (editName.trim()) {
                      onRenamePerson(activePerson.id, editName.trim());
                    }
                  }}
                  className="mt-4 flex flex-wrap items-center gap-2 border-b border-slate-100 pb-4"
                >
                  <input
                    type="text"
                    value={editName || activePerson.name}
                    onChange={(e) => setEditName(e.target.value)}
                    aria-label="Edit friend display name"
                    className="w-56 rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <UserPlus size={13} /> Save name
                  </button>
                </form>

                {/* Ledger history */}
                <h3 className="mt-4 text-xs font-semibold text-slate-700">History</h3>
                <div className="mt-2 divide-y divide-slate-100">
                  {activePerson.history.map((h) => (
                    <div
                      key={h.id}
                      className="flex flex-wrap items-center justify-between gap-2 py-3"
                    >
                      <div className="min-w-0">
                        <div className="text-xs font-semibold text-slate-900">
                          {h.description}
                        </div>
                        <div className="mt-0.5 truncate font-mono text-[11px] text-slate-400">
                          {h.narration}
                        </div>
                        <div className="mt-0.5 text-[11px] text-slate-500">{h.date}</div>
                      </div>
                      <span
                        className={`font-mono text-xs font-semibold tabular-nums shrink-0 ${
                          h.direction === 'repaid' ? 'text-emerald-700' : 'text-slate-900'
                        }`}
                      >
                        {h.direction === 'repaid' ? '+' : ''}
                        {formatINR(h.amount, { decimals: 2 })}
                      </span>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
