import React, { useEffect, useState } from 'react';
import { motion } from 'motion/react';
import { ArrowLeft, ChevronRight, Scissors, UserPlus, Users } from 'lucide-react';
import { getJSON, postForm } from '../api/client';
import { fetchInbox, InboxData } from '../api/inbox';
import { useLoad } from '../api/money';
import { QuestionForm } from '../components/QuestionForm';
import { Btn, Card, dayLabel, Empty, ErrorNote, Input, rs, Spinner, SubTabs } from '../components/ui';
import { formatINR } from '../utils/format';

interface Person {
  key: string;
  name: string;
  owesMe: number;
  iOwe: number;
  openItems: number;
  upis: string[];
  names: string[];
  lines: { date: string; account: string; amount: number; text: string }[];
  moreLines: number;
}
interface PeopleData {
  people: Person[];
  owesMe: number;
  iOwe: number;
}

const initials = (n: string) =>
  n
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join('');

const status = (p: Person) =>
  p.owesMe > 0
    ? 'owes you'
    : p.iOwe > 0
      ? 'you owe'
      : p.owesMe < 0
        ? 'paid back more than recorded'
        : 'all square';

export const PeopleView: React.FC<{ isMobile: boolean; onToast: (m: string) => void }> = ({ isMobile, onToast }) => {
  const [tab, setTab] = useState<'balances' | 'shares'>('balances');
  const [selected, setSelected] = useState<string | null>(null);
  const [drill, setDrill] = useState(false);
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const { data, error } = useLoad<PeopleData>(() => getJSON('/people'), [reload]);
  const [shares, setShares] = useState<InboxData | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    if (tab === 'shares') fetchInbox().then(setShares).catch((e) => onToast(String(e.message)));
  }, [tab, reload, onToast]);

  const person = data?.people.find((p) => p.key === selected) ?? data?.people[0];
  useEffect(() => setName(person?.name ?? ''), [person?.key, person?.name]);

  const rename = async () => {
    if (!person || !name.trim()) return;
    setBusy(true);
    try {
      onToast(await postForm('/people/rename', [['key', person.key], ['name', name.trim()]]));
      setReload((r) => r + 1);
    } catch (e) {
      onToast(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  const shareQs = shares?.questions.filter((q) => q.kind === 'share') ?? [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SubTabs
          id="people-tabs"
          value={tab}
          onChange={setTab}
          tabs={[
            { id: 'balances', label: 'Who owes what' },
            { id: 'shares', label: <span className="inline-flex items-center gap-1.5"><Scissors size={13} /> Friend shares</span> },
          ]}
        />
        {data && (
          <span className="text-xs text-slate-500">
            Friends owe you <strong className="font-mono text-emerald-700">{formatINR(rs(data.owesMe))}</strong>
            {data.iOwe > 0 && (
              <>
                {' '}
                · you owe <strong className="font-mono">{formatINR(rs(data.iOwe))}</strong>
              </>
            )}
          </span>
        )}
      </div>

      {error && <ErrorNote text={error} />}

      {tab === 'shares' ? (
        !shares ? (
          <Spinner />
        ) : shareQs.length === 0 ? (
          <Card>
            <Empty title="Nothing to match">Every payment from a friend is explained: a loan paid back, a share of a bill, or a gift.</Empty>
          </Card>
        ) : (
          <div className="space-y-4">
            <p className="text-xs text-slate-500">
              Money friends sent you that matches no loan. Pick the bill it was their share of, and your spend on that bill
              goes down by their share.
            </p>
            {problem && <ErrorNote text={problem} />}
            {shareQs.map((q) => (
              <Card key={q.id}>
                <span className="text-xs font-medium text-amber-800">{q.badge}</span>
                <h2 className="mt-1 font-display text-base font-semibold text-slate-900">{q.heading}</h2>
                <div className="mt-4">
                  <QuestionForm
                    q={q}
                    isMobile={isMobile}
                    onError={setProblem}
                    onSaved={(m) => {
                      if (m) onToast(m);
                      setReload((r) => r + 1);
                    }}
                  />
                </div>
              </Card>
            ))}
          </div>
        )
      ) : !data ? (
        !error && <Spinner />
      ) : data.people.length === 0 ? (
        <Card>
          <Empty title="No people yet">
            People appear once your statements show money to or from someone by name (UPI, NEFT, IMPS).
          </Empty>
        </Card>
      ) : (
        <div className={`grid gap-5 ${isMobile ? 'grid-cols-1' : 'grid-cols-12'}`}>
          {(!isMobile || !drill) && (
            <div className={`min-w-0 ${isMobile ? '' : 'col-span-4'}`}>
              <div className="divide-y divide-slate-100 overflow-hidden rounded-2xl border border-slate-200 bg-white">
                {data.people.map((p) => {
                  const on = person?.key === p.key && !isMobile;
                  const amt = p.owesMe > 0 ? p.owesMe : p.iOwe > 0 ? p.iOwe : 0;
                  return (
                    <button
                      key={p.key}
                      type="button"
                      onClick={() => {
                        setSelected(p.key);
                        if (isMobile) setDrill(true);
                      }}
                      className={`flex w-full items-center justify-between gap-3 p-3.5 text-left transition-colors ${
                        on ? 'bg-indigo-50/70' : 'hover:bg-slate-50'
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[11px] font-semibold text-slate-600">
                          {initials(p.name) || <Users size={14} />}
                        </span>
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-slate-900">{p.name}</div>
                          <div className="truncate text-xs text-slate-500">{status(p)}</div>
                        </div>
                      </div>
                      <div className="flex shrink-0 items-center gap-1.5">
                        {amt > 0 ? (
                          <span className={`font-mono text-xs font-semibold tabular-nums ${p.owesMe > 0 ? 'text-emerald-700' : 'text-slate-900'}`}>
                            {formatINR(rs(amt))}
                          </span>
                        ) : (
                          <span className="text-[11px] text-slate-400">settled</span>
                        )}
                        {isMobile && <ChevronRight size={14} className="text-slate-400" />}
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {(!isMobile || drill) && person && (
            <motion.div
              key={person.key}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18, ease: [0.16, 1, 0.3, 1] }}
              className={`min-w-0 ${isMobile ? '' : 'col-span-8'}`}
            >
              <Card>
                {isMobile && (
                  <button
                    type="button"
                    onClick={() => setDrill(false)}
                    className="mb-3 inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600"
                  >
                    <ArrowLeft size={14} /> Everyone
                  </button>
                )}
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="font-display text-xl font-semibold text-slate-900">
                      {person.owesMe > 0
                        ? `${person.name} owes you ${formatINR(rs(person.owesMe))}`
                        : person.iOwe > 0
                          ? `You owe ${person.name} ${formatINR(rs(person.iOwe))}`
                          : person.name}
                    </h2>
                    <p className="mt-1 text-xs text-slate-500">
                      {person.openItems > 0 && <>{person.openItems} open items · </>}
                      {status(person)}
                    </p>
                    {(person.upis.length > 0 || person.names.length > 0) && (
                      <p className="mt-1 break-words text-[11px] text-slate-500">
                        Seen in statements as <span className="font-mono text-slate-700">{[...person.upis, ...person.names].join(' · ')}</span>
                      </p>
                    )}
                  </div>
                </div>

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    rename();
                  }}
                  className="mt-4 flex flex-wrap items-center gap-2 border-b border-slate-100 pb-4"
                >
                  <Input aria-label="Name" value={name} onChange={(e) => setName(e.target.value)} className="!w-56 max-w-full" />
                  <Btn type="submit" busy={busy} disabled={!name.trim() || name.trim() === person.name}>
                    <UserPlus size={13} /> Save name
                  </Btn>
                </form>

                <h3 className="mt-4 text-xs font-semibold text-slate-700">History</h3>
                <div className="mt-2 divide-y divide-slate-100">
                  {person.lines.length === 0 && <p className="py-3 text-xs text-slate-500">No lines with them yet.</p>}
                  {[...person.lines].reverse().map((l, i) => (
                    <div key={i} className="flex items-start justify-between gap-3 py-3">
                      <div className="min-w-0">
                        <div className="break-words font-mono text-[11px] text-slate-600">{l.text}</div>
                        <div className="mt-0.5 text-[11px] text-slate-500">
                          {dayLabel(l.date)} · {l.account}
                        </div>
                      </div>
                      <span
                        className={`shrink-0 font-mono text-xs font-semibold tabular-nums ${l.amount < 0 ? 'text-emerald-700' : 'text-slate-900'}`}
                      >
                        {formatINR(rs(Math.abs(l.amount)), { decimals: 2 })}
                        <span className="ml-1 font-sans text-[10px] font-medium text-slate-500">
                          {l.amount < 0 ? 'back' : 'out'}
                        </span>
                      </span>
                    </div>
                  ))}
                  {person.moreLines > 0 && <p className="py-2 text-[11px] text-slate-500">and {person.moreLines} older lines</p>}
                </div>
              </Card>
            </motion.div>
          )}
        </div>
      )}
    </div>
  );
};
