// Фильтры поиска живут в URL: ссылкой можно поделиться, «назад» работает как ожидаешь.
// Все поля, кроме города, необязательные; пустые значения просто не пишутся в URL.

import type { Employment, Experience, Schedule, Sort, WorkFormat } from "./types";

export const DEFAULT_CITY = "moscow";
export const DEFAULT_COUNTRY = "RU";

export const EXPERIENCES: Experience[] = ["none", "lt1", "1-3", "3-6", "6+"];
export const SCHEDULES: Schedule[] = ["full_day", "shift", "flexible", "part_time", "rotation", "side_job"];
export const WORK_FORMATS: WorkFormat[] = ["office", "remote", "hybrid", "rotation"];
export const EMPLOYMENTS: Employment[] = ["labor", "gph", "internship"];
export const SORTS: Sort[] = ["fresh", "salary", "relevance"];
export const PUBLISHED_WITHIN = [1, 3, 7, 30] as const;

export interface Filters {
  city: string;
  /** Страна для city=all («вся страна»); у иностранных городов — их страна. */
  country: string;
  q: string;
  experience: Experience[];
  schedule: Schedule[];
  work_format: WorkFormat[];
  employment: Employment[];
  salary_from: number | null;
  relocation: boolean;
  published_within: number | null;
  sort: Sort;
}

export type MultiKey = "experience" | "schedule" | "work_format" | "employment";

type RawParams = Record<string, string | string[] | undefined> | URLSearchParams;

function getAll(params: RawParams, key: string): string[] {
  const values =
    params instanceof URLSearchParams
      ? [...params.getAll(key), ...params.getAll(`${key}[]`)]
      : [params[key], params[`${key}[]`]].flat().filter((v): v is string => typeof v === "string");
  return values.flatMap((v) => v.split(",")).map((v) => v.trim()).filter(Boolean);
}

function pick<T extends string>(values: string[], allowed: readonly T[]): T[] {
  // Неизвестные значения молча отбрасываем: кривая ссылка не должна ломать страницу
  // Порядок канонический (как в toSearchParams), чтобы URL → фильтры → URL не менялся
  return [...new Set(values)].filter((v): v is T => (allowed as readonly string[]).includes(v)).sort();
}

function positiveInt(value: string | undefined): number | null {
  const n = Number(value?.replace(/\s/g, ""));
  return Number.isInteger(n) && n > 0 ? n : null;
}

export function parseFilters(params: RawParams): Filters {
  const one = (key: string) => getAll(params, key)[0];
  const sort = one("sort");
  return {
    city: one("city") || DEFAULT_CITY,
    country: (one("country") || DEFAULT_COUNTRY).toUpperCase(),
    q: one("q") ?? "",
    experience: pick(getAll(params, "experience"), EXPERIENCES),
    schedule: pick(getAll(params, "schedule"), SCHEDULES),
    work_format: pick(getAll(params, "work_format"), WORK_FORMATS),
    employment: pick(getAll(params, "employment"), EMPLOYMENTS),
    salary_from: positiveInt(one("salary_from")),
    relocation: ["1", "true", "yes"].includes((one("relocation") ?? "").toLowerCase()),
    published_within: positiveInt(one("published_within")),
    sort: SORTS.includes(sort as Sort) ? (sort as Sort) : "fresh",
  };
}

/** Фильтры → query string. Порядок стабильный, чтобы одинаковые поиски давали одинаковый URL. */
export function toSearchParams(f: Filters, extra: Record<string, string | number> = {}): URLSearchParams {
  const p = new URLSearchParams();
  p.set("city", f.city);
  if (f.country !== DEFAULT_COUNTRY) p.set("country", f.country);
  if (f.q.trim()) p.set("q", f.q.trim());
  for (const key of ["experience", "schedule", "work_format", "employment"] as const) {
    for (const value of [...f[key]].sort()) p.append(key, value);
  }
  if (f.salary_from) p.set("salary_from", String(f.salary_from));
  if (f.relocation) p.set("relocation", "true");
  if (f.published_within) p.set("published_within", String(f.published_within));
  if (f.sort !== "fresh") p.set("sort", f.sort);
  for (const [k, v] of Object.entries(extra)) p.set(k, String(v));
  return p;
}

export function toggle<K extends MultiKey>(f: Filters, key: K, value: Filters[K][number]): Filters {
  const current = f[key] as string[];
  const next = current.includes(value) ? current.filter((v) => v !== value) : [...current, value];
  return { ...f, [key]: next };
}

/** Быстрые чипы главного экрана: значение одной группы или флаг. */
export const QUICK_CHIPS = [
  { id: "relocation", key: "relocation", value: "true" },
  { id: "remote", key: "work_format", value: "remote" },
  { id: "no_experience", key: "experience", value: "none" },
  { id: "rotation", key: "schedule", value: "rotation" },
  { id: "hybrid", key: "work_format", value: "hybrid" },
  { id: "side_job", key: "schedule", value: "side_job" },
  { id: "shift", key: "schedule", value: "shift" },
] as const satisfies readonly { id: string; key: MultiKey | "relocation"; value: string }[];

export type QuickChip = (typeof QUICK_CHIPS)[number];

export function toggleChip(f: Filters, chip: QuickChip): Filters {
  if (chip.key === "relocation") return { ...f, relocation: !f.relocation };
  return toggle(f, chip.key, chip.value as never);
}

export type QuickChipId = (typeof QUICK_CHIPS)[number]["id"];

export function isChipActive(f: Filters, chip: QuickChip): boolean {
  if (chip.key === "relocation") return f.relocation;
  return (f[chip.key] as string[]).includes(chip.value);
}

/** Сколько фильтров задано помимо города и текста — для бейджа на кнопке «Фильтры». */
export function activeFilterCount(f: Filters): number {
  return (
    f.experience.length +
    f.schedule.length +
    f.work_format.length +
    f.employment.length +
    (f.salary_from ? 1 : 0) +
    (f.relocation ? 1 : 0) +
    (f.published_within ? 1 : 0)
  );
}

export function clearFilters(f: Filters): Filters {
  return {
    ...f,
    experience: [],
    schedule: [],
    work_format: [],
    employment: [],
    salary_from: null,
    relocation: false,
    published_within: null,
  };
}
