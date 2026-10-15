"use client";

import clsx from "clsx";
import { Heart, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type HTMLAttributes, type PointerEvent } from "react";
import { t } from "@/i18n";
import { searchVacancies } from "@/lib/api";
import { parseFilters, toSearchParams } from "@/lib/filters";
import { formatSalary } from "@/lib/format";
import { toggleSaved, useHidden, useSaved } from "@/lib/store";
import type { VacancyCard } from "@/lib/types";
import { VacancyBadges } from "../vacancy/badges";
import { FoundOn } from "../vacancy/vacancy-card";

const COMMIT_PX = 110; // насколько утащить карточку, чтобы решение засчиталось

export function SwipeFeed() {
  const searchParams = useSearchParams();
  const filtersKey = toSearchParams(parseFilters(new URLSearchParams(searchParams.toString()))).toString();
  // Новые фильтры — новая лента: сбрасываем состояние через key, а не эффектом
  return <Feed key={filtersKey} filtersKey={filtersKey} />;
}

function Feed({ filtersKey }: { filtersKey: string }) {
  const [queue, setQueue] = useState<VacancyCard[]>([]);
  const [page, setPage] = useState(0); // последняя загруженная страница
  const [requested, setRequested] = useState(1); // какую страницу хотим
  const [pages, setPages] = useState(1);
  const [failed, setFailed] = useState(false);
  const [drag, setDrag] = useState(0);
  const [leaving, setLeaving] = useState<"left" | "right" | null>(null);
  const [dragging, setDragging] = useState(false);
  const start = useRef<number | null>(null);
  const seen = useRef(new Set<number>()); // пропущенные в этой сессии не возвращаются с новыми страницами
  const saved = useSaved();
  const hidden = useHidden();
  const loading = requested > page && !failed;

  useEffect(() => {
    if (requested <= page) return;
    let cancelled = false;
    searchVacancies(parseFilters(new URLSearchParams(filtersKey)), requested).then((res) => {
      if (cancelled) return;
      if (!res.ok) {
        setFailed(true);
        return;
      }
      const fresh = res.data.items.filter((c) => !seen.current.has(c.id));
      fresh.forEach((c) => seen.current.add(c.id));
      setQueue((q) => [...q, ...fresh]);
      setPage(res.data.page);
      setPages(res.data.pages);
    });
    return () => {
      cancelled = true;
    };
  }, [requested, page, filtersKey]);

  // Уже сохранённые и скрытые в ленте не показываем
  const visible = queue.filter((c) => !hidden.includes(c.id) && !saved[c.id]);
  const current = visible[0];
  const next = visible[1];

  // Карточки заканчиваются — просим следующую страницу (обновление состояния при рендере
  // по условию — штатный приём React для производного состояния)
  if (!loading && visible.length < 3 && page < pages && requested === page) {
    setRequested(page + 1);
  }

  const decide = useCallback(
    (direction: "left" | "right") => {
      if (!current || leaving) return;
      setLeaving(direction);
      setTimeout(() => {
        if (direction === "right") toggleSaved(current);
        setQueue((q) => q.filter((c) => c.id !== current.id));
        setLeaving(null);
        setDrag(0);
      }, 180);
    },
    [current, leaving],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.target instanceof HTMLInputElement) return;
      if (e.key === "ArrowRight") decide("right");
      if (e.key === "ArrowLeft") decide("left");
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [decide]);

  function onPointerDown(e: PointerEvent) {
    start.current = e.clientX;
    setDragging(true);
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
  }
  function onPointerMove(e: PointerEvent) {
    if (start.current !== null) setDrag(e.clientX - start.current);
  }
  function onPointerUp() {
    start.current = null;
    setDragging(false);
    if (drag > COMMIT_PX) decide("right");
    else if (drag < -COMMIT_PX) decide("left");
    else setDrag(0);
  }

  if (failed) return <p className="text-center text-danger">{t.error.body}</p>;

  if (!current) {
    if (loading) return <div className="skeleton mx-auto h-[420px] max-w-md rounded-[28px]" />;
    return (
      <div className="mx-auto max-w-md rounded-[28px] bg-surface px-6 py-10 text-center shadow-card ring-1 ring-line/60">
        <p className="text-5xl" aria-hidden>
          🏁
        </p>
        <p className="mt-4 font-semibold text-muted">{t.feed.done}</p>
        <Link href={`/?${filtersKey}`} className="mt-5 inline-flex h-11 items-center rounded-full bg-lime px-5 font-bold text-lime-ink">
          {t.feed.toList}
        </Link>
      </div>
    );
  }

  const offset = leaving === "right" ? 600 : leaving === "left" ? -600 : drag;
  const intent = offset > 40 ? "right" : offset < -40 ? "left" : null;

  return (
    <div className="mx-auto max-w-md space-y-5">
      <div className="relative h-[440px] select-none">
        {next && <FeedCard card={next} className="scale-[0.95] opacity-70" aria-hidden />}
        <FeedCard
          card={current}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
          style={{
            transform: `translateX(${offset}px) rotate(${offset / 20}deg)`,
            transition: dragging ? "none" : "transform 180ms ease-out",
          }}
          className="cursor-grab touch-pan-y active:cursor-grabbing"
          stamp={intent}
        />
      </div>

      <div className="flex items-center justify-center gap-5">
        <button
          type="button"
          onClick={() => decide("left")}
          aria-label={t.feed.skip}
          className="grid size-16 place-items-center rounded-full bg-surface text-muted shadow-card ring-1 ring-line transition-transform hover:text-ink active:scale-90"
        >
          <X className="size-7" aria-hidden />
        </button>
        <button
          type="button"
          onClick={() => decide("right")}
          aria-label={t.feed.save}
          className="bg-hero grid size-16 place-items-center rounded-full text-white shadow-card transition-transform active:scale-90"
        >
          <Heart className="size-7 fill-current" aria-hidden />
        </button>
      </div>
      <p className="sr-only" aria-live="polite">
        {current.title}, {current.employer}
      </p>
    </div>
  );
}

function FeedCard({
  card,
  className,
  stamp,
  ...props
}: {
  card: VacancyCard;
  className?: string;
  stamp?: "left" | "right" | null;
} & HTMLAttributes<HTMLDivElement>) {
  const salary = formatSalary(card.salary);
  return (
    <div
      {...props}
      className={clsx(
        "absolute inset-0 flex flex-col overflow-hidden rounded-[28px] bg-surface p-6 shadow-card ring-1 ring-line/60",
        className,
      )}
    >
      <div className="bg-hero absolute inset-x-0 top-0 h-2" aria-hidden />
      {stamp && (
        <span
          className={clsx(
            "absolute top-6 rounded-xl border-4 px-3 py-1 font-display text-xl font-extrabold uppercase",
            stamp === "right" ? "right-6 rotate-12 border-pink text-pink" : "left-6 -rotate-12 border-muted text-muted",
          )}
          aria-hidden
        >
          {stamp === "right" ? t.feed.save : t.feed.skip}
        </span>
      )}
      <FoundOn card={card} />
      <h2 className="mt-3 font-display text-2xl leading-tight font-extrabold text-balance">{card.title}</h2>
      <p className="mt-2 font-semibold text-muted">{[card.employer, card.city?.name].filter(Boolean).join(" · ")}</p>
      <p className="mt-4 text-2xl font-extrabold">{salary ?? <span className="text-base text-muted">{t.card.salaryUnknown}</span>}</p>
      <VacancyBadges card={card} className="mt-4" />
      {card.snippet && <p className="mt-4 line-clamp-5 text-[15px] leading-relaxed text-muted">{card.snippet}</p>}
      <Link
        href={`/vacancy/${card.id}`}
        className="mt-auto pt-4 text-sm font-bold text-accent-ink hover:underline"
        onPointerDown={(e) => e.stopPropagation()}
      >
        {t.card.open} →
      </Link>
    </div>
  );
}
