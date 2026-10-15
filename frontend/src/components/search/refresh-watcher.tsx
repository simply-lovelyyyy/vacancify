"use client";

import { LoaderCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { t } from "@/i18n";

const POLL_MS = 3000;
const GIVE_UP_MS = 90_000; // источники бывают медленными: «Работа России» ~30 с на 300 вакансий

/**
 * Бэкенд ответил из своей БД и в фоне дособирает свежие вакансии (refreshing: true).
 * Опрашиваем лёгкий /refresh-status (он не считается поиском) и, когда досбор закончился,
 * один раз перезапрашиваем выдачу. Пока ждём — показываем статус, выдача остаётся на месте.
 */
export function RefreshWatcher({ active, query }: { active: boolean; query: string }) {
  const router = useRouter();

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const startedAt = Date.now();
    let timer: ReturnType<typeof setTimeout>;

    async function poll() {
      try {
        const res = await fetch(`/api/vacancies/refresh-status?${query}`, { signal: controller.signal });
        const body = (await res.json()) as { refreshing: boolean };
        if (!body.refreshing) {
          router.refresh();
          return;
        }
      } catch {
        if (controller.signal.aborted) return;
      }
      if (Date.now() - startedAt < GIVE_UP_MS) timer = setTimeout(poll, POLL_MS);
    }

    timer = setTimeout(poll, POLL_MS);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [active, query, router]);

  if (!active) return null;
  return (
    <p role="status" className="flex items-center gap-2 text-sm font-semibold text-muted">
      <LoaderCircle className="size-4 animate-spin text-accent" aria-hidden />
      {t.results.refreshing}
    </p>
  );
}
