import { TriangleAlert } from "lucide-react";
import Link from "next/link";
import { format, plural, t } from "@/i18n";
import { searchVacancies } from "@/lib/api";
import { clearFilters, toSearchParams, type Filters } from "@/lib/filters";
import { sourcesLine } from "@/lib/format";
import { ErrorState } from "../states";
import { RefreshWatcher } from "./refresh-watcher";
import { ResultsList } from "./results-list";

function vibe(f: Filters): string {
  if (f.relocation) return t.vibe.relocation;
  if (f.schedule.includes("rotation") || f.work_format.includes("rotation")) return t.vibe.rotation;
  if (f.work_format.includes("remote") || f.city === "remote") return t.vibe.remote;
  if (f.experience.includes("none")) return t.vibe.no_experience;
  return t.vibe.default;
}

export async function Results({ filters }: { filters: Filters }) {
  const res = await searchVacancies(filters);
  if (!res.ok) {
    if (res.status === 422) return <ErrorState title={t.error.title} body={res.message} />;
    return <ErrorState title={t.error.title} body={t.error.body} retryHref={`/?${toSearchParams(filters)}`} />;
  }
  const data = res.data;
  const degraded = data.degraded_sources.map((d) => d.label);

  return (
    <section aria-labelledby="results-title" className="space-y-4 transition-opacity group-has-data-pending:opacity-50">
      {degraded.length > 0 && (
        <p role="status" className="flex items-start gap-2 rounded-2xl bg-accent-soft px-4 py-3 text-sm font-semibold text-accent-ink">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          {format(degraded.length > 1 ? t.results.degradedMany : t.results.degraded, {
            sources: sourcesLine(degraded),
          })}
        </p>
      )}

      <RefreshWatcher active={data.refreshing} query={toSearchParams(filters).toString()} />

      {data.total === 0 ? (
        data.refreshing ? null : <EmptyState filters={filters} />
      ) : (
        <>
          <div className="flex items-baseline justify-between gap-3">
            <h2 id="results-title" className="font-display text-xl font-extrabold" aria-live="polite">
              {plural(t.results.found, data.total)}
            </h2>
            <p className="text-sm font-semibold text-muted">{vibe(filters)}</p>
          </div>
          {/* key меняется и после досбора (новый total / первая карточка) — список пересобирается */}
          <ResultsList
            key={`${toSearchParams(filters)}|${data.total}|${data.items[0]?.id ?? ""}`}
            initial={data}
            filters={filters}
          />
        </>
      )}
    </section>
  );
}

function EmptyState({ filters }: { filters: Filters }) {
  const href = (f: Filters) => `/?${toSearchParams(f)}`;
  const suggestions: { label: string; href: string }[] = [];
  if (filters.q) suggestions.push({ label: format(t.empty.clearQuery, { q: filters.q }), href: href({ ...filters, q: "" }) });
  if (JSON.stringify(clearFilters(filters)) !== JSON.stringify(filters))
    suggestions.push({ label: t.empty.resetAll, href: href(clearFilters(filters)) });
  if (filters.city !== "all" && filters.city !== "remote")
    suggestions.push({ label: t.empty.tryCountry, href: href({ ...filters, city: "all" }) });
  if (filters.relocation) suggestions.push({ label: t.chips.relocation + " ✕", href: href({ ...filters, relocation: false }) });

  return (
    <div className="animate-rise rounded-[28px] bg-surface px-6 py-10 text-center shadow-card ring-1 ring-line/60">
      <p className="text-5xl" aria-hidden>
        🫥
      </p>
      <h2 id="results-title" className="mt-4 font-display text-xl font-extrabold text-balance">
        {t.empty.title}
      </h2>
      {suggestions.length > 0 && (
        <>
          <p className="mt-2 text-muted">{t.empty.hint}</p>
          <ul className="mt-5 flex flex-wrap justify-center gap-2">
            {suggestions.map((s) => (
              <li key={s.href}>
                <Link href={s.href} className="inline-flex h-10 items-center rounded-full bg-lime px-4 text-sm font-bold text-lime-ink">
                  {s.label}
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export function ResultsSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label={t.results.loading}>
      <div className="skeleton h-7 w-48" />
      {[0, 1, 2].map((i) => (
        <div key={i} className="space-y-3 rounded-[24px] bg-surface p-5 shadow-card ring-1 ring-line/60">
          <div className="skeleton h-3 w-40" />
          <div className="skeleton h-6 w-3/4" />
          <div className="skeleton h-4 w-1/2" />
          <div className="skeleton h-6 w-32" />
          <div className="flex gap-2">
            <div className="skeleton h-6 w-16 rounded-full" />
            <div className="skeleton h-6 w-20 rounded-full" />
          </div>
        </div>
      ))}
    </div>
  );
}
