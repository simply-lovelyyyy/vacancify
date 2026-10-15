"use client";

import clsx from "clsx";
import { X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { t } from "@/i18n";
import {
  clearFilters,
  EMPLOYMENTS,
  EXPERIENCES,
  PUBLISHED_WITHIN,
  SCHEDULES,
  toggle,
  WORK_FORMATS,
  type Filters,
  type MultiKey,
} from "@/lib/filters";

interface Props {
  open: boolean;
  filters: Filters;
  onClose: () => void;
  onApply: (filters: Filters) => void;
}

/**
 * Все фильтры. Нативный <dialog>: фокус внутри, Esc закрывает, фон недоступен.
 * На мобилке — шторка снизу, на десктопе — окно по центру.
 */
export function FiltersDialog({ open, filters, onClose, onApply }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const [draft, setDraft] = useState(filters);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      setDraft(filters);
      dialog.showModal();
    } else if (!open && dialog.open) {
      dialog.close();
    }
  }, [open, filters]);

  const group = <K extends MultiKey>(key: K, values: readonly Filters[K][number][], labels: Record<string, string>) => (
    <ChipRow>
      {values.map((value) => {
        const active = (draft[key] as string[]).includes(value);
        return (
          <Chip key={value} active={active} onClick={() => setDraft(toggle(draft, key, value))}>
            {labels[value]}
          </Chip>
        );
      })}
    </ChipRow>
  );

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      aria-labelledby="filters-title"
      className="m-0 mt-auto max-h-[90dvh] w-full max-w-none rounded-t-[28px] bg-surface p-0 text-ink shadow-card backdrop:bg-black/50 backdrop:backdrop-blur-sm sm:m-auto sm:max-w-lg sm:rounded-[28px]"
    >
      <form
        method="dialog"
        className="flex max-h-[90dvh] flex-col"
        onSubmit={(e) => {
          e.preventDefault();
          onApply(draft);
        }}
      >
        <div className="flex items-center justify-between px-5 pt-5 pb-3">
          <h2 id="filters-title" className="font-display text-xl font-extrabold">
            {t.filters.title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label={t.filters.close}
            className="grid size-10 place-items-center rounded-full hover:bg-surface-2"
          >
            <X className="size-5" aria-hidden />
          </button>
        </div>

        <div className="flex-1 space-y-6 overflow-y-auto px-5 pb-4">
          <Section title={t.filters.experience}>{group("experience", EXPERIENCES, t.experience)}</Section>
          <Section title={t.filters.schedule}>{group("schedule", SCHEDULES, t.schedule)}</Section>
          <Section title={t.filters.work_format}>{group("work_format", WORK_FORMATS, t.work_format)}</Section>
          <Section title={t.filters.employment}>{group("employment", EMPLOYMENTS, t.employment)}</Section>

          <Section title={t.filters.salary_from} htmlFor="salary-from">
            <input
              id="salary-from"
              inputMode="numeric"
              placeholder={t.filters.salaryPlaceholder}
              value={draft.salary_from ? new Intl.NumberFormat("ru-RU").format(draft.salary_from) : ""}
              onChange={(e) => {
                const n = Number(e.target.value.replace(/\D/g, ""));
                setDraft({ ...draft, salary_from: n > 0 ? n : null });
              }}
              className="h-12 w-full rounded-2xl border border-line bg-bg px-4 text-[16px] font-semibold outline-none focus:border-accent"
            />
          </Section>

          <Section title={t.filters.published_within}>
            <ChipRow>
              <Chip active={!draft.published_within} onClick={() => setDraft({ ...draft, published_within: null })}>
                {t.filters.anyTime}
              </Chip>
              {PUBLISHED_WITHIN.map((days) => (
                <Chip
                  key={days}
                  active={draft.published_within === days}
                  onClick={() => setDraft({ ...draft, published_within: days })}
                >
                  {t.published[days]}
                </Chip>
              ))}
            </ChipRow>
          </Section>
        </div>

        <div className="flex gap-3 border-t border-line px-5 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <button
            type="button"
            onClick={() => setDraft(clearFilters(draft))}
            className="h-12 rounded-2xl px-5 font-bold text-muted hover:bg-surface-2 hover:text-ink"
          >
            {t.filters.reset}
          </button>
          <button type="submit" className="bg-hero h-12 flex-1 rounded-2xl font-bold text-white shadow-card active:scale-[0.98]">
            {t.filters.apply}
          </button>
        </div>
      </form>
    </dialog>
  );
}

function Section({ title, children, htmlFor }: { title: string; children: ReactNode; htmlFor?: string }) {
  const Heading = htmlFor ? "label" : "h3";
  return (
    <section className="space-y-2.5">
      <Heading htmlFor={htmlFor} className="block text-sm font-bold text-muted">
        {title}
      </Heading>
      {children}
    </section>
  );
}

function ChipRow({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap gap-2">{children}</div>;
}

function Chip({ active, onClick, children }: { active: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={clsx(
        "h-10 rounded-full border px-4 text-sm font-bold transition-all active:scale-95",
        active ? "border-transparent bg-lime text-lime-ink" : "border-line bg-bg hover:border-accent",
      )}
    >
      {children}
    </button>
  );
}
