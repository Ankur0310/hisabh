import React from 'react';
import {
  ArrowLeftRight,
  Banknote,
  Briefcase,
  Car,
  CreditCard,
  Film,
  HeartPulse,
  Home,
  Landmark,
  Lightbulb,
  Package,
  Plane,
  ShoppingBag,
  ShoppingCart,
  TrendingUp,
  UserCheck,
  Utensils,
  Wallet,
  Zap,
} from 'lucide-react';

interface CategoryIconProps {
  category: string;
  size?: number;
  className?: string;
}

const CATEGORY_MAP: Record<
  string,
  { icon: React.ComponentType<{ size?: number; className?: string }>; bg: string; fg: string }
> = {
  'Rent & Housing': { icon: Home, bg: 'bg-indigo-50', fg: 'text-indigo-600' },
  Salary: { icon: Briefcase, bg: 'bg-emerald-50', fg: 'text-emerald-600' },
  Interest: { icon: Landmark, bg: 'bg-teal-50', fg: 'text-teal-600' },
  'Food & Dining': { icon: Utensils, bg: 'bg-amber-50', fg: 'text-amber-600' },
  Travel: { icon: Plane, bg: 'bg-sky-50', fg: 'text-sky-600' },
  Shopping: { icon: ShoppingBag, bg: 'bg-violet-50', fg: 'text-violet-600' },
  Transport: { icon: Car, bg: 'bg-orange-50', fg: 'text-orange-600' },
  'Groceries & Quick Commerce': {
    icon: ShoppingCart,
    bg: 'bg-lime-50',
    fg: 'text-lime-700',
  },
  'Health & Fitness': { icon: HeartPulse, bg: 'bg-rose-50', fg: 'text-rose-600' },
  'Bills & Utilities': { icon: Lightbulb, bg: 'bg-yellow-50', fg: 'text-yellow-700' },
  Entertainment: { icon: Film, bg: 'bg-fuchsia-50', fg: 'text-fuchsia-600' },
  Miscellaneous: { icon: Package, bg: 'bg-slate-100', fg: 'text-slate-600' },
  Transfer: { icon: ArrowLeftRight, bg: 'bg-slate-100', fg: 'text-slate-600' },
  Investment: { icon: TrendingUp, bg: 'bg-emerald-50', fg: 'text-emerald-700' },
  People: { icon: UserCheck, bg: 'bg-indigo-50', fg: 'text-indigo-600' },
  'Opening balance': { icon: Wallet, bg: 'bg-slate-100', fg: 'text-slate-600' },
  'Fees & Charges': { icon: Zap, bg: 'bg-slate-100', fg: 'text-slate-600' },
  'Credit card': { icon: CreditCard, bg: 'bg-rose-50', fg: 'text-rose-600' },
  Cash: { icon: Banknote, bg: 'bg-emerald-50', fg: 'text-emerald-600' },
};

export const CategoryIcon: React.FC<CategoryIconProps> = ({
  category,
  size = 16,
  className = '',
}) => {
  const matchedKey =
    Object.keys(CATEGORY_MAP).find((key) =>
      category.toLowerCase().includes(key.toLowerCase())
    ) ?? 'Miscellaneous';

  const { icon: Icon, bg, fg } = CATEGORY_MAP[matchedKey];

  return (
    <span
      className={`inline-flex shrink-0 items-center justify-center rounded-lg ${bg} ${fg} ${className}`}
      style={{ width: size + 14, height: size + 14 }}
      aria-hidden="true"
    >
      <Icon size={size} />
    </span>
  );
};
