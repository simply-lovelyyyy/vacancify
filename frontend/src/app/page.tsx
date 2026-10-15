import { Suspense } from "react";
import { Results, ResultsSkeleton } from "@/components/search/results";
import { SearchControls } from "@/components/search/search-controls";
import { t } from "@/i18n";
import { parseFilters } from "@/lib/filters";

export default function HomePage({ searchParams }: PageProps<"/">) {
  return (
    // .group: выдача приглушается, пока у фильтров есть data-pending (смена поиска в процессе)
    <div className="group space-y-6 pt-6 sm:pt-10">
      <header className="space-y-2">
        <h1 className="font-display text-[34px] leading-[1.05] font-extrabold tracking-tight text-balance sm:text-5xl">
          Кем хочешь <span className="text-hero">работать?</span>
        </h1>
        <p className="max-w-xl text-[15px] font-medium text-muted">{t.app.description}</p>
      </header>

      <Suspense fallback={<ControlsSkeleton />}>
        <SearchControls />
      </Suspense>

      <Suspense fallback={<ResultsSkeleton />}>
        {searchParams.then((sp) => (
          <Results filters={parseFilters(sp)} />
        ))}
      </Suspense>
    </div>
  );
}

function ControlsSkeleton() {
  return (
    <div className="space-y-4" aria-hidden>
      <div className="h-[76px] rounded-[28px] bg-surface shadow-card ring-1 ring-line/70 sm:h-16" />
      <div className="flex gap-2">
        {[88, 104, 72, 80].map((w) => (
          <div key={w} className="skeleton h-10 rounded-full" style={{ width: w }} />
        ))}
      </div>
    </div>
  );
}
