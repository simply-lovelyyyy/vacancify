"use client";

import { Bell, Check, Copy, Loader2 } from "lucide-react";
import { useState } from "react";
import { t } from "@/i18n";
import { createSubscriptionLink } from "@/lib/api";
import type { Filters } from "@/lib/filters";

/** «Следить в Telegram»: получаем ссылку на бота с параметром этого поиска и открываем её. */
export function WatchButton({ filters }: { filters: Filters }) {
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");
  // Код поиска на случай, если Telegram не передал его боту по ссылке (Telegram Desktop
  // в уже открытом чате шлёт голый /start) — тогда код присылают боту сообщением
  const [code, setCode] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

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
    setCode(res.data.code);
    if (tab) tab.location.href = res.data.url;
    else window.location.href = res.data.url;
    setState("idle");
  }

  async function copy() {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="space-y-2">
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
        <span
          className="text-xs text-muted"
          role={state === "error" ? "alert" : undefined}
        >
          {state === "error" ? t.watch.error : t.watch.hint}
        </span>
      </div>
      {code && (
        <p className="flex flex-wrap items-center gap-2 rounded-2xl bg-surface-2 px-4 py-2.5 text-sm">
          <span>{t.watch.codeHint}</span>
          <code className="rounded-lg bg-surface px-2 py-0.5 font-mono font-bold">
            {code}
          </code>
          <button
            type="button"
            onClick={copy}
            className="flex items-center gap-1 font-bold text-accent-ink hover:underline"
          >
            {copied ? (
              <Check className="size-4" aria-hidden />
            ) : (
              <Copy className="size-4" aria-hidden />
            )}
            {copied ? t.watch.copied : t.watch.copy}
          </button>
        </p>
      )}
    </div>
  );
}
