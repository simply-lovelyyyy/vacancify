// Контракт бэкенда: backend/app/api/schemas.py

export type Experience = "none" | "lt1" | "1-3" | "3-6" | "6+";
export type Schedule = "full_day" | "shift" | "flexible" | "part_time" | "rotation" | "side_job";
export type WorkFormat = "office" | "remote" | "hybrid" | "rotation";
export type Employment = "labor" | "gph" | "internship";
export type Sort = "fresh" | "salary" | "relevance";
/** Признаки мошенничества (backend/app/quality/scam.py) */
export type RiskFlag =
  | "prepayment"
  | "drop_scheme"
  | "personal_data"
  | "easy_money"
  | "crypto"
  | "messenger_only"
  | "too_good";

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
  /** Пусто — всё в порядке. Необязательное: у сохранённых раньше карточек поля нет */
  risk_flags?: RiskFlag[];
  /** Зарплата выше верхнего квартиля по тем же критериям */
  above_market?: boolean;
  sources: SourceLink[];
}

/** Зарплаты по рынку, ₽ в месяц (середина вилки) */
export interface SalaryStats {
  count: number;
  p25: number;
  median: number;
  p75: number;
}

export interface VacancyDetail extends VacancyCard {
  description: string | null;
  /** Зарплаты похожих вакансий в том же городе (или стране) */
  market: SalaryStats | null;
}

export interface SearchResponse {
  items: VacancyCard[];
  total: number;
  page: number;
  per_page: number;
  pages: number;
  sort: Sort;
  degraded_sources: { source: string; label: string }[];
  /** null — мало вакансий с зарплатой, чтобы говорить о рынке */
  salary_stats: SalaryStats | null;
  /** Бэкенд в фоне дособирает вакансии под эти критерии — выдачу стоит перезапросить */
  refreshing: boolean;
}

/** Что включено на сервере (GET /api/features) */
export interface Features {
  telegram: boolean;
  translate: boolean;
}

/** Перевод и выжимка вакансии (POST /api/vacancies/{id}/translate) */
export interface Translation {
  title: string;
  summary: string;
  requirements: string[];
  work_language: string;
  visa_relocation: string;
  salary: string;
  description: string;
}

export interface ApiError {
  error: { code: string; field: string | null; message: string };
}
