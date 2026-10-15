"use client";

import clsx from "clsx";
import { EyeOff, Heart } from "lucide-react";
import Link from "next/link";
import { t } from "@/i18n";
import { formatSalary, relativeDate, salaryNote } from "@/lib/format";
import { setHidden, toggleSaved, useSaved } from "@/lib/store";
import type { VacancyCard as Card } from "@/lib/types";
import { VacancyBadges } from "./badges";

/** Короткие подписи площадок для строки «Найдено на: hh · SJ · сайт компании». */
const SHORT: Record<string, string> = { hh: "hh", superjob: "SJ", trudvsem: "Работа России" };

export function FoundOn({ card }: { card: Card }) {
  const labels = card.sources.map((s) => (s.is_company_site ? t.card.companySite : (SHORT[s.source] ?? s.label)));
  return (
    <p className="truncate text-xs font-semibold text-muted">
      {t.card.foundOn} <span className="text-ink">{[...new Set(labels)].join(" · ")}</span>
    </p>
  );
}

export function VacancyCardView({ card, onHide }: { card: Card; onHide?: (id: number) => void }) {
  const saved = !!useSaved()[card.id];
  const salary = formatSalary(card.salary);
  const note = salaryNote(card.salary);
  const place = [card.employer, card.city?.name].filter(Boolean).join(" · ");

  return (
    <article className="group/card animate-rise relative rounded-[24px] bg-surface p-5 shadow-card ring-1 ring-line/60 transition-all hover:-translate-y-0.5 hover:ring-accent/40">
      <div className="mb-2 flex items-center justify-between gap-3">
        <FoundOn card={card} />
        <time dateTime={card.published_at} suppressHydrationWarning className="shrink-0 text-xs text-muted">
          {relativeDate(card.published_at)}
        </time>
      </div>

      <h3 className="font-display text-lg leading-snug font-extrabold text-balance">
        {/* Вся карточка кликабельна, а кнопки лежат поверх ссылки */}
        <Link href={`/vacancy/${card.id}`} className="after:absolute after:inset-0 after:rounded-[24px]">
          {card.title}
        </Link>
      </h3>
      {place && <p className="mt-1 text-sm font-medium text-muted">{place}</p>}

      <p className="mt-3 flex items-baseline gap-2">
        {salary ? (
          <>
            <span className="text-xl font-extrabold tracking-tight">{salary}</span>
            {note && <span className="text-xs text-muted">{note}</span>}
          </>
        ) : (
          <span className="rounded-full border border-dashed border-line px-2.5 py-0.5 text-xs font-semibold text-muted">
            {t.card.salaryUnknown}
          </span>
        )}
      </p>

      <VacancyBadges card={card} className="mt-3" />

      <div className="relative z-10 mt-4 flex items-center gap-2">
        <button
          type="button"
          aria-pressed={saved}
          onClick={() => toggleSaved(card)}
          className={clsx(
            "flex h-10 items-center gap-1.5 rounded-full px-4 text-sm font-bold transition-all active:scale-95",
            saved ? "bg-pink text-white" : "bg-surface-2 text-ink hover:bg-accent-soft",
          )}
        >
          <Heart className={clsx("size-4", saved && "animate-pop fill-current")} aria-hidden />
          {saved ? t.card.saved : t.card.save}
        </button>
        {onHide && (
          <button
            type="button"
            onClick={() => {
              setHidden(card.id, true);
              onHide(card.id);
            }}
            className="flex h-10 items-center gap-1.5 rounded-full px-3 text-sm font-semibold text-muted hover:bg-surface-2 hover:text-ink"
          >
            <EyeOff className="size-4" aria-hidden />
            {t.card.hide}
          </button>
        )}
        {card.has_company_site && (
          <span className="ml-auto hidden text-xs font-bold text-accent-ink sm:inline">✦ {t.card.onCompanySite}</span>
        )}
      </div>
    </article>
  );
}
