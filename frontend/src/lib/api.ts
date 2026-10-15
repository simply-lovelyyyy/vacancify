import { toSearchParams, type Filters } from "./filters";
import type { ApiError, City, SearchResponse, VacancyDetail } from "./types";

// На сервере ходим в FastAPI напрямую; в браузере — через rewrite /api/* (next.config.ts),
// поэтому CORS не нужен, а адрес бэкенда не попадает в клиентский бандл.
function base(): string {
  return typeof window === "undefined" ? (process.env.BACKEND_URL ?? "http://localhost:8000") : "";
}

export type Result<T> = { ok: true; data: T } | { ok: false; status: number; message: string };

async function get<T>(path: string, init?: RequestInit): Promise<Result<T>> {
  try {
    const res = await fetch(`${base()}${path}`, { ...init, headers: { Accept: "application/json" } });
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as ApiError | null;
      return { ok: false, status: res.status, message: body?.error.message ?? res.statusText };
    }
    return { ok: true, data: (await res.json()) as T };
  } catch (e) {
    return { ok: false, status: 0, message: e instanceof Error ? e.message : String(e) };
  }
}

export function searchVacancies(filters: Filters, page = 1, signal?: AbortSignal) {
  const qs = toSearchParams(filters, page > 1 ? { page } : {});
  return get<SearchResponse>(`/api/vacancies?${qs}`, { signal });
}

export function getVacancy(id: number) {
  return get<VacancyDetail>(`/api/vacancies/${id}`);
}

export function getCities(q = "", signal?: AbortSignal) {
  const qs = new URLSearchParams(q ? { q, limit: "8" } : { limit: "100" });
  return get<City[]>(`/api/cities?${qs}`, { signal });
}

export function getSuggestions(q: string, signal?: AbortSignal) {
  return get<string[]>(`/api/suggest?${new URLSearchParams({ q })}`, { signal });
}
