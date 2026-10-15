import { en } from "./en";
import { ru, type Dictionary } from "./ru";

export type { Dictionary };
export type Locale = "ru" | "en";

const dictionaries: Record<Locale, Dictionary> = { ru, en };

// Пока интерфейс только на русском. Чтобы включить английский, достаточно выбирать
// локаль здесь (cookie / Accept-Language / префикс пути) — компоненты берут строки из t.
export const locale: Locale = "ru";
export const t: Dictionary = dictionaries[locale];

export function format(template: string, params: Record<string, string | number> = {}): string {
  return template.replace(/\{(\w+)\}/g, (_, key: string) => String(params[key] ?? `{${key}}`));
}

type PluralForms = { one: string; few: string; many: string; other: string };

export function plural(forms: PluralForms, n: number): string {
  const rule = new Intl.PluralRules(t.locale).select(n) as keyof PluralForms;
  return format(forms[rule] ?? forms.other, { n: formatNumber(n) });
}

export function formatNumber(n: number): string {
  return new Intl.NumberFormat(t.locale).format(n);
}
