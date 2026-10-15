"use client";

import { format, t } from "@/i18n";
import { clearHidden, useHidden, useSaved } from "@/lib/store";
import { VacancyCardView } from "./vacancy/vacancy-card";

export function SavedList() {
  const saved = Object.values(useSaved()).sort((a, b) => b.published_at.localeCompare(a.published_at));
  const hiddenCount = useHidden().length;

  return (
    <div className="space-y-3">
      {saved.length === 0 ? (
        <div className="rounded-[28px] bg-surface px-6 py-10 text-center shadow-card ring-1 ring-line/60">
          <p className="text-5xl" aria-hidden>
            💜
          </p>
          <p className="mx-auto mt-4 max-w-sm font-semibold text-muted">{t.saved.empty}</p>
        </div>
      ) : (
        <ul className="space-y-3">
          {saved.map((card) => (
            <li key={card.id}>
              <VacancyCardView card={card} />
            </li>
          ))}
        </ul>
      )}
      {hiddenCount > 0 && (
        <button type="button" onClick={clearHidden} className="text-sm font-bold text-accent-ink hover:underline">
          {format(t.saved.clearHidden, { n: hiddenCount })}
        </button>
      )}
    </div>
  );
}
