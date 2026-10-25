"use client";

import { Bell, Loader2 } from "lucide-react";
import { useState } from "react";
import { t } from "@/i18n";
import { createSubscriptionLink } from "@/lib/api";
import type { Filters } from "@/lib/filters";

/** «Следить в Telegram»: получаем ссылку на бота с параметром этого поиска и открываем её. */
export function WatchButton({ filters }: { filters: Filters }) {
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");

  async function watch() {
    // Окно открываем сразу, по клику: открытое после await браузер может счесть всплывающим
    const tab = window.open("", "_blank");
    setState("loading");
    const res = await createSubscriptionLink(filters);
    if (!res.ok) {
      tab?.close();
      setState("error");
      return;
    }
    if (tab) tab.location.href = res.data.url;
    else window.location.href = res.data.url;
    setState("idle");
  }

  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <button
        type="button"
        onClick={watch}
        disabled={state === "loading"}
        className="flex h-10 items-center gap-2 rounded-full bg-accent-soft px-4 text-sm font-bold text-accent-ink transition-transform hover:brightness-95 active:scale-95 disabled:opacity-60"
      >
        {state === "loading" ? (
          <Loader2 className="size-4 animate-spin" aria-hidden />
        ) : (
          <Bell className="size-4" aria-hidden />
        )}
        {t.watch.button}
      </button>
      <span className="text-xs text-muted" role={state === "error" ? "alert" : undefined}>
        {state === "error" ? t.watch.error : t.watch.hint}
      </span>
    </div>
  );
}
