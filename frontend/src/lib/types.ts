// Контракт бэкенда: backend/app/api/schemas.py

export type Experience = "none" | "lt1" | "1-3" | "3-6" | "6+";
export type Schedule = "full_day" | "shift" | "flexible" | "part_time" | "rotation" | "side_job";
export type WorkFormat = "office" | "remote" | "hybrid" | "rotation";
export type Employment = "labor" | "gph" | "internship";
export type Sort = "fresh" | "salary" | "relevance";

export interface City {
  slug: string;
  name: string;
  region: string | null;
  country: string;
}

export interface Salary {
  from: number | null;
  to: number | null;
  currency: string | null;
  gross: boolean | null;
  period: "month" | "year" | "hour" | "shift" | "rotation" | "service" | null;
}

export interface SourceLink {
  source: string;
  label: string;
  url: string;
  published_at: string;
  is_company_site: boolean;
}

export interface VacancyCard {
  id: number;
  title: string;
  employer: string | null;
  city: City | null;
  salary: Salary | null;
  experience: Experience | null;
  schedule: Schedule[];
  work_format: WorkFormat[];
  employment: Employment[];
  snippet: string | null;
  published_at: string;
  has_company_site: boolean;
  relocation: boolean;
  sources: SourceLink[];
}

export interface VacancyDetail extends VacancyCard {
  description: string | null;
}

export interface SearchResponse {
  items: VacancyCard[];
  total: number;
  page: number;
  per_page: number;
  pages: number;
  sort: Sort;
  degraded_sources: { source: string; label: string }[];
  /** Бэкенд в фоне дособирает вакансии под эти критерии — выдачу стоит перезапросить */
  refreshing: boolean;
}

export interface ApiError {
  error: { code: string; field: string | null; message: string };
}
