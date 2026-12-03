export function formatINR(
  amount: number,
  options?: { decimals?: number; showPlus?: boolean; absolute?: boolean }
): string {
  const decimals = options?.decimals ?? 0;
  const absVal = Math.abs(amount);
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(absVal);

  if (options?.absolute) {
    return `₹${formatted}`;
  }
  if (amount < 0) {
    return `-₹${formatted}`;
  }
  if (options?.showPlus && amount > 0) {
    return `+₹${formatted}`;
  }
  return `₹${formatted}`;
}

export function formatINRCompact(amount: number): string {
  const absVal = Math.abs(amount);
  const sign = amount < 0 ? '-' : '';
  if (absVal >= 10000000) {
    return `${sign}₹${(absVal / 10000000).toFixed(2).replace(/\.00$/, '')}Cr`;
  }
  if (absVal >= 100000) {
    return `${sign}₹${(absVal / 100000).toFixed(1).replace(/\.0$/, '')}L`;
  }
  if (absVal >= 1000) {
    return `${sign}₹${Math.round(absVal / 1000)}K`;
  }
  return `${sign}₹${absVal}`;
}

export function cn(...classes: Array<string | false | null | undefined>): string {
  return classes.filter(Boolean).join(' ');
}
