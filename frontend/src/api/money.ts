import { useEffect, useState } from 'react';
import { AccountItem, TransactionItem } from '../types/finance';
import { getJSON } from './client';

export interface ComingUp {
  payee: string;
  date: string;
  dateLabel: string;
  state: 'due' | 'missing';
  amount: number;
  direction: 'in' | 'out';
}

export interface MoneySummary {
  accounts: AccountItem[];
  netWorth: number;
  accountsTotal: number;
  friendsOwe: number;
  youOwe: number;
  comingUp: ComingUp[];
}

export interface AccountLines {
  account: AccountItem;
  lines: TransactionItem[];
  total: number;
  page: number;
  pages: number;
  points: { date: string; balance: number }[];
}

export interface TransactionsPage {
  transactions: TransactionItem[];
  page: number;
  more: boolean;
  start: string;
  end: string;
}

export const fetchMoney = () => getJSON<MoneySummary>('/money/accounts');
export const fetchLines = (code: string, f: string, page: number) =>
  getJSON<AccountLines>(`/money/accounts/${encodeURIComponent(code)}/lines`, { f, page });
export const fetchTransactions = (p: { q?: string; account?: string; category?: string; kind?: string; page?: number }) =>
  getJSON<TransactionsPage>('/transactions', p);
export const fetchCategories = () =>
  getJSON<{ categories: { name: string; kind: string }[] }>('/categories');

/** Load something once its inputs change; keeps the last result while the next one loads. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let live = true;
    setLoading(true);
    load()
      .then((d) => live && (setData(d), setError(null)))
      .catch((e) => live && setError(String(e.message ?? e)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading, setData };
}
