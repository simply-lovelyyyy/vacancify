import { format, formatNumber, plural, t } from "@/i18n";
import type { Salary } from "./types";

const CURRENCY_SIGN: Record<string, string> = { RUB: "₽", USD: "$", EUR: "€", KZT: "₸" };

export function formatSalary(salary: Salary | null): string | null {
  if (!salary || (salary.from == null && salary.to == null)) return null;
  const sign = CURRENCY_SIGN[salary.currency ?? ""] ?? salary.currency ?? "";
  const n = (v: number) => formatNumber(v);
  let text: string;
  if (salary.from != null && salary.to != null && salary.from !== salary.to) {
    text = `${n(salary.from)} – ${n(salary.to)}`;
  } else if (salary.from != null) {
    text = salary.to === salary.from ? n(salary.from) : format(t.card.salaryFrom, { from: n(salary.from) });
  } else {
    text = format(t.card.salaryTo, { to: n(salary.to!) });
  }
  return `${text} ${sign}`.trim();
}

export function salaryNote(salary: Salary | null): string | null {
  if (salary?.gross == null) return null;
  return salary.gross ? t.card.gross : t.card.net;
}

/** «сегодня» / «вчера» / «3 дня назад» / «12 марта». */
export function relativeDate(iso: string, now: Date = new Date()): string {
  const date = new Date(iso);
  const startOf = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((startOf(now) - startOf(date)) / 86_400_000);
  if (days <= 0) return t.card.today;
  if (days === 1) return t.card.yesterday;
  if (days < 7) return plural(t.card.daysAgo, days);
  return new Intl.DateTimeFormat(t.locale, {
    day: "numeric",
    month: "long",
    ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  }).format(date);
}

export function sourcesLine(labels: string[]): string {
  return new Intl.ListFormat(t.locale, { style: "long", type: "conjunction" }).format(labels);
}
