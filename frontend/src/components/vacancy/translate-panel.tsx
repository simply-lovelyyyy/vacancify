"use client";

import { Languages, Loader2 } from "lucide-react";
import { useState } from "react";
import { t } from "@/i18n";
import { translateVacancy } from "@/lib/api";
import type { Translation } from "@/lib/types";

/** Описание на русском? Тогда кнопка не нужна. Грубо, по доле кириллицы среди букв. */
export function looksRussian(text: string | null): boolean {
  if (!text) return true;
  const letters = text.match(/\p{L}/gu) ?? [];
  if (letters.length < 40) return true;
  const cyrillic = letters.filter((c) => /[а-яё]/i.test(c)).length;
  return cyrillic / letters.length > 0.5;
}

export function TranslatePanel({ id }: { id: number }) {
  const [state, setState] = useState<"idle" | "loading" | "error">("idle");
  const [error, setError] = useState("");
  const [data, setData] = useState<Translation | null>(null);
  const [full, setFull] = useState(false);

  async function run() {
    setState("loading");
    const res = await translateVacancy(id);
    if (!res.ok) {
      setError(res.message);
      setState("error");
      return;
    }
    setData(res.data);
    setState("idle");
  }

  if (!data) {
    return (
      <div className="space-y-1">
        <button
          type="button"
          onClick={run}
          disabled={state === "loading"}
          className="flex h-11 items-center gap-2 rounded-full bg-accent-soft px-5 text-sm font-bold text-accent-ink transition-transform active:scale-95 disabled:opacity-60"
        >
          {state === "loading" ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Languages className="size-4" aria-hidden />}
          {state === "loading" ? t.translate.loading : t.translate.button}
        </button>
        {state === "error" && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
      </div>
    );
  }

  const facts: [string, string][] = (
    [
      [t.translate.language, data.work_language],
      [t.translate.visa, data.visa_relocation],
      [t.translate.salary, data.salary],
    ] as [string, string][]
  ).filter(([, value]) => value.trim());

  return (
    <section aria-labelledby="tr" className="space-y-4 rounded-[28px] bg-surface p-5 shadow-card ring-1 ring-accent/30">
      <div>
        <h2 id="tr" className="flex items-center gap-2 font-display text-lg font-extrabold">
          <Languages className="size-5 text-accent-ink" aria-hidden />
          {t.translate.title}
        </h2>
        <p className="mt-1 text-sm font-semibold text-muted">{data.title}</p>
      </div>
      <p>{data.summary}</p>
      {data.requirements.length > 0 && (
        <div>
          <h3 className="text-sm font-bold">{t.translate.requirements}</h3>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
            {data.requirements.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}
      {facts.length > 0 && (
        <dl className="grid gap-2 text-sm sm:grid-cols-3">
          {facts.map(([label, value]) => (
            <div key={label} className="rounded-2xl bg-surface-2 px-3 py-2">
              <dt className="text-xs font-semibold text-muted">{label}</dt>
              <dd className="font-bold">{value}</dd>
            </div>
          ))}
        </dl>
      )}
      <button type="button" onClick={() => setFull((v) => !v)} className="text-sm font-bold text-accent-ink hover:underline">
        {full ? t.translate.hide : t.translate.full}
      </button>
      {full && <div className="text-[15px] leading-relaxed whitespace-pre-line">{data.description}</div>}
      <p className="text-xs text-muted">{t.translate.note}</p>
    </section>
  );
}
