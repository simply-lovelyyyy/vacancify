"use client";

import clsx from "clsx";
import { Heart } from "lucide-react";
import { t } from "@/i18n";
import { toggleSaved, useSaved } from "@/lib/store";
import type { VacancyCard } from "@/lib/types";

export function SaveButton({ card }: { card: VacancyCard }) {
  const saved = !!useSaved()[card.id];
  // В localStorage кладём только поля карточки: описание может быть большим
  const snapshot: VacancyCard = {
    id: card.id,
    title: card.title,
    employer: card.employer,
    city: card.city,
    salary: card.salary,
    experience: card.experience,
    schedule: card.schedule,
    work_format: card.work_format,
    employment: card.employment,
    snippet: card.snippet,
    published_at: card.published_at,
    has_company_site: card.has_company_site,
    relocation: card.relocation,
    risk_flags: card.risk_flags,
    above_market: card.above_market,
    sources: card.sources,
  };
  return (
    <button
      type="button"
      aria-pressed={saved}
      onClick={() => toggleSaved(snapshot)}
      className={clsx(
        "flex h-11 items-center gap-2 rounded-full px-5 font-bold transition-all active:scale-95",
        saved ? "bg-pink text-white" : "bg-surface-2 hover:bg-accent-soft",
      )}
    >
      <Heart className={clsx("size-4", saved && "animate-pop fill-current")} aria-hidden />
      {saved ? t.card.saved : t.card.save}
    </button>
  );
}
