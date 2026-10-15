"use client";

import clsx from "clsx";
import { Layers, Search, SlidersHorizontal, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { t } from "@/i18n";
import { getSuggestions } from "@/lib/api";
import {
  activeFilterCount,
  DEFAULT_CITY,
  isChipActive,
  QUICK_CHIPS,
  SORTS,
  toggleChip,
  toSearchParams,
  type Filters,
} from "@/lib/filters";
import { rememberedCity } from "@/lib/store";
import type { Sort } from "@/lib/types";
import { Combobox, type ComboOption } from "../ui/combobox";
import { CityPicker } from "./city-picker";
import { FiltersDialog } from "./filters-dialog";
import { useFilters } from "./use-filters";

export function SearchControls() {
  const { filters, apply, isPending } = useFilters();
  const [filtersOpen, setFiltersOpen] = useState(false);
  useRememberedCity(filters, apply);

  return (
    <div data-pending={isPending ? "" : undefined} className="space-y-4">
      <div className="relative rounded-[28px] bg-surface p-2 shadow-card ring-1 ring-line/70 transition-shadow focus-within:ring-2 focus-within:ring-accent sm:flex sm:items-center sm:gap-2">
        <SearchBox key={filters.q} filters={filters} apply={apply} />
        <div className="mx-3 h-px bg-line sm:mx-0 sm:h-8 sm:w-px" aria-hidden />
        <CityPicker
          value={filters.city}
          country={filters.country}
          onChange={(city, country) => apply({ ...filters, city, country })}
        />
      </div>

      <QuickChips filters={filters} apply={apply} />

      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setFiltersOpen(true)}
          className="flex h-10 items-center gap-2 rounded-full border border-line bg-surface px-4 text-sm font-semibold transition-colors hover:border-accent"
        >
          <SlidersHorizontal className="size-4" aria-hidden />
          {t.filters.open}
          {activeFilterCount(filters) > 0 && (
            <span className="grid size-5 place-items-center rounded-full bg-accent text-[11px] text-white">
              {activeFilterCount(filters)}
            </span>
          )}
        </button>
        <SortSelect value={filters.sort} hasQuery={!!filters.q} onChange={(sort) => apply({ ...filters, sort })} />
        <Link
          href={`/feed?${toSearchParams(filters)}`}
          className="ml-auto flex h-10 items-center gap-2 rounded-full px-3 text-sm font-semibold text-accent-ink hover:bg-accent-soft"
        >
          <Layers className="size-4" aria-hidden />
          {t.feed.title}
        </Link>
      </div>

      <FiltersDialog
        open={filtersOpen}
        filters={filters}
        onClose={() => setFiltersOpen(false)}
        onApply={(next) => {
          setFiltersOpen(false);
          apply(next);
        }}
      />
    </div>
  );
}

/** Без города в URL подставляем последний выбранный (localStorage). */
function useRememberedCity(filters: Filters, apply: (f: Filters, o?: { replace?: boolean }) => void) {
  const searchParams = useSearchParams();
  const hasCity = searchParams.has("city");
  useEffect(() => {
    if (hasCity) return;
    // хранится «slug|страна» (старый формат — просто slug)
    const [city, country = "RU"] = (rememberedCity() ?? "").split("|");
    if (city && city !== DEFAULT_CITY) apply({ ...filters, city, country }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- только при первом заходе
  }, [hasCity]);
}

function SearchBox({ filters, apply }: { filters: Filters; apply: (f: Filters) => void }) {
  const [text, setText] = useState(filters.q);
  const [suggestions, setSuggestions] = useState<string[]>([]);

  useEffect(() => {
    const needle = text.trim();
    if (needle.length < 2 || needle === filters.q) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      const res = await getSuggestions(needle, controller.signal);
      if (res.ok) setSuggestions(res.data);
    }, 200);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [text, filters.q]);

  const options: ComboOption[] = (text.trim().length >= 2 ? suggestions : [])
    .filter((s) => s.toLowerCase() !== text.trim().toLowerCase())
    .map((s) => ({ value: s, label: s }));

  function submit(raw: string) {
    const q = raw.trim();
    if (q === filters.q) return;
    // «По смыслу» без текста не имеет смысла — возвращаемся к свежим
    apply({ ...filters, q, sort: !q && filters.sort === "relevance" ? "fresh" : filters.sort });
  }

  return (
    <form
      role="search"
      className="flex-1 px-3 py-2"
      onSubmit={(e) => {
        e.preventDefault();
        submit(text);
      }}
    >
      <Combobox
        label={t.hero.title}
        value={text}
        onInput={setText}
        onSelect={(o) => {
          setText(o.value);
          submit(o.value);
        }}
        onSubmit={() => submit(text)}
        options={options}
        placeholder={t.hero.placeholder}
        icon={<Search className="size-5 shrink-0 text-muted" aria-hidden />}
        inputClassName="h-11 text-[17px] font-medium"
        trailing={
          text ? (
            <button
              type="button"
              aria-label={t.hero.clear}
              onClick={() => {
                setText("");
                submit("");
              }}
              className="grid size-8 shrink-0 place-items-center rounded-full text-muted hover:bg-surface-2 hover:text-ink"
            >
              <X className="size-4" aria-hidden />
            </button>
          ) : null
        }
      />
    </form>
  );
}

function QuickChips({ filters, apply }: { filters: Filters; apply: (f: Filters) => void }) {
  return (
    <div
      role="group"
      aria-label={t.filters.title}
      className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none] sm:mx-0 sm:flex-wrap sm:px-0"
    >
      {QUICK_CHIPS.map((chip) => {
        const active = isChipActive(filters, chip);
        return (
          <button
            key={chip.id}
            type="button"
            aria-pressed={active}
            onClick={() => apply(toggleChip(filters, chip))}
            className={clsx(
              "h-10 shrink-0 rounded-full border px-4 text-sm font-bold whitespace-nowrap transition-all active:scale-95",
              active
                ? "animate-pop border-transparent bg-lime text-lime-ink shadow-card"
                : "border-line bg-surface text-ink hover:border-accent",
            )}
          >
            {active && <span aria-hidden>✓ </span>}
            {t.chips[chip.id]}
          </button>
        );
      })}
    </div>
  );
}

function SortSelect({ value, hasQuery, onChange }: { value: Sort; hasQuery: boolean; onChange: (s: Sort) => void }) {
  return (
    <label className="relative flex h-10 items-center rounded-full border border-line bg-surface pr-3 pl-4 text-sm font-semibold hover:border-accent">
      <span className="sr-only">{t.sort.label}</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value as Sort)}
        className="appearance-none bg-transparent pr-5 outline-none"
      >
        {SORTS.filter((s) => s !== "relevance" || hasQuery).map((s) => (
          <option key={s} value={s}>
            {t.sort[s]}
          </option>
        ))}
      </select>
      <span aria-hidden className="pointer-events-none absolute right-3 text-muted">
        ▾
      </span>
    </label>
  );
}
