"use client";

import { LoaderCircle } from "lucide-react";
import { useState } from "react";
import { t } from "@/i18n";
import { searchVacancies } from "@/lib/api";
import type { Filters } from "@/lib/filters";
import { setHidden, useHidden } from "@/lib/store";
import type { SearchResponse, VacancyCard } from "@/lib/types";
import { VacancyCardView } from "../vacancy/vacancy-card";

/**
 * Первая страница приходит с сервера, следующие догружаем из браузера.
 * Компонент монтируется заново на каждый новый поиск (key в results.tsx).
 */
export function ResultsList({ initial, filters }: { initial: SearchResponse; filters: Filters }) {
  const [items, setItems] = useState<VacancyCard[]>(initial.items);
  const [page, setPage] = useState(initial.page);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const [justHidden, setJustHidden] = useState<number[]>([]);
  const hidden = useHidden();

  const hasMore = page < initial.pages;

  async function loadMore() {
    setLoading(true);
    setFailed(false);
    const res = await searchVacancies(filters, page + 1);
    if (res.ok) {
      setItems((current) => {
        const seen = new Set(current.map((c) => c.id));
        return [...current, ...res.data.items.filter((c) => !seen.has(c.id))];
      });
      setPage(res.data.page);
    } else {
      setFailed(true);
    }
    setLoading(false);
  }

  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {items.map((card) => {
          if (justHidden.includes(card.id)) {
            return (
              <li key={card.id} className="flex items-center justify-between rounded-[24px] border border-dashed border-line px-5 py-3 text-sm text-muted">
                <span>{t.card.hidden}</span>
                <button
                  type="button"
                  className="font-bold text-accent-ink hover:underline"
                  onClick={() => {
                    setHidden(card.id, false);
                    setJustHidden((ids) => ids.filter((id) => id !== card.id));
                  }}
                >
                  {t.card.undo}
                </button>
              </li>
            );
          }
          if (hidden.includes(card.id)) return null;
          return (
            <li key={card.id}>
              <VacancyCardView card={card} onHide={(id) => setJustHidden((ids) => [...ids, id])} />
            </li>
          );
        })}
      </ul>

      <div aria-live="polite" className="pt-2 text-center">
        {hasMore ? (
          <button
            type="button"
            onClick={loadMore}
            disabled={loading}
            className="inline-flex h-12 items-center gap-2 rounded-full border border-line bg-surface px-6 font-bold shadow-card transition-colors hover:border-accent disabled:opacity-60"
          >
            {loading && <LoaderCircle className="size-4 animate-spin" aria-hidden />}
            {loading ? t.results.loading : t.results.loadMore}
          </button>
        ) : (
          <p className="text-sm text-muted">{t.results.end}</p>
        )}
        {failed && <p className="mt-2 text-sm text-danger">{t.error.body}</p>}
      </div>
    </div>
  );
}
