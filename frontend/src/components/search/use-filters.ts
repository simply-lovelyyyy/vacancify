"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useOptimistic, useTransition } from "react";
import { parseFilters, toSearchParams, type Filters } from "@/lib/filters";

/**
 * Фильтры из URL + мгновенная реакция UI.
 * Новое значение показывается на том же кадре (useOptimistic), а навигация с новой
 * выдачей идёт в transition — пока она грузится, isPending подсвечивает ожидание
 * (паттерн из node_modules/next/dist/docs/01-app/02-guides/interactive-apps.md, шаг 3).
 */
export function useFilters() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const filters = parseFilters(new URLSearchParams(searchParams.toString()));
  const [optimistic, setOptimistic] = useOptimistic(filters);
  const [isPending, startTransition] = useTransition();

  function apply(next: Filters, { replace = false } = {}) {
    startTransition(() => {
      setOptimistic(next);
      const url = `/?${toSearchParams(next)}`;
      if (replace) router.replace(url, { scroll: false });
      else router.push(url, { scroll: false });
    });
  }

  return { filters: optimistic, apply, isPending };
}
