import { format, formatNumber, plural, t } from "@/i18n";
import type { Salary, SalaryStats } from "./types";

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

/** «58 тыс.», «1,3 млн» — для сводок, где точные рубли не нужны. */
export function formatCompactRub(n: number): string {
  return `${new Intl.NumberFormat(t.locale, { notation: "compact", maximumSignificantDigits: 2 }).format(n)} ₽`;
}

/** «Обычно 58 тыс. – 87 тыс. ₽ · медиана 60 тыс. ₽» или «Обычно около 60 тыс. ₽», если разброса нет. */
export function formatMarket(stats: SalaryStats): string {
  const [from, to, median] = [stats.p25, stats.p75, stats.median].map(formatCompactRub);
  if (from === to) return format(t.market.around, { value: median });
  return `${format(t.market.range, { from, to })} · ${format(t.market.median, { value: median })}`;
}

/** «в год · до вычета» — период (если не месяц) и налоги, если источник их указал. */
export function salaryNote(salary: Salary | null): string | null {
  if (!salary) return null;
  const parts = [
    salary.period && salary.period !== "month" ? t.card.period[salary.period] : null,
    salary.gross == null ? null : salary.gross ? t.card.gross : t.card.net,
  ].filter(Boolean);
  return parts.length ? parts.join(" · ") : null;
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
