import { ArrowLeft, ExternalLink, ShieldAlert, Wallet } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ErrorState } from "@/components/states";
import { VacancyBadges } from "@/components/vacancy/badges";
import { SaveButton } from "@/components/vacancy/save-button";
import { looksRussian, TranslatePanel } from "@/components/vacancy/translate-panel";
import { format, plural, t } from "@/i18n";
import { getFeatures, getVacancy } from "@/lib/api";
import { formatMarket, formatSalary, relativeDate, salaryNote } from "@/lib/format";

export async function generateMetadata({ params }: PageProps<"/vacancy/[id]">): Promise<Metadata> {
  const { id } = await params;
  const res = await getVacancy(Number(id));
  if (!res.ok) return { title: t.error.notFoundTitle };
  const v = res.data;
  const description = [v.employer, v.city?.name, formatSalary(v.salary)].filter(Boolean).join(" · ");
  // превью ссылки на вакансию в мессенджерах — с её названием, а не общим заголовком сайта
  return { title: v.title, description, openGraph: { title: v.title, description } };
}

export default function VacancyPage({ params }: PageProps<"/vacancy/[id]">) {
  return (
    <div className="space-y-6 pt-6">
      <Link href="/" className="inline-flex items-center gap-1.5 rounded-full py-1 text-sm font-bold text-muted hover:text-ink">
        <ArrowLeft className="size-4" aria-hidden />
        {t.detail.back}
      </Link>
      <Suspense fallback={<DetailSkeleton />}>
        {params.then(({ id }) => (
          <VacancyDetailView id={id} />
        ))}
      </Suspense>
    </div>
  );
}

async function VacancyDetailView({ id }: { id: string }) {
  if (!/^\d+$/.test(id)) notFound();
  const [res, features] = await Promise.all([getVacancy(Number(id)), getFeatures()]);
  if (!res.ok) {
    if (res.status === 404) notFound();
    return <ErrorState title={t.error.title} body={t.error.body} retryHref={`/vacancy/${id}`} backHref="/" />;
  }
  const v = res.data;
  const salary = formatSalary(v.salary);
  const note = salaryNote(v.salary);
  const canTranslate = features.ok && features.data.translate && !looksRussian(v.description);

  return (
    <article className="animate-rise space-y-6">
      <header className="space-y-3">
        <p className="text-sm font-semibold text-muted">
          {[v.employer, v.city?.name].filter(Boolean).join(" · ")} ·{" "}
          <time dateTime={v.published_at} suppressHydrationWarning>
            {relativeDate(v.published_at)}
          </time>
        </p>
        <h1 className="font-display text-3xl leading-tight font-extrabold text-balance sm:text-4xl">{v.title}</h1>
        <p className="flex items-baseline gap-2">
          {salary ? (
            <>
              <span className="text-2xl font-extrabold">{salary}</span>
              {note && <span className="text-sm text-muted">{note}</span>}
            </>
          ) : (
            <span className="rounded-full border border-dashed border-line px-3 py-1 text-sm font-semibold text-muted">
              {t.card.salaryUnknown}
            </span>
          )}
        </p>
        <VacancyBadges card={v} />
        {v.market && (
          <div className="rounded-2xl bg-surface-2 px-4 py-3 text-sm">
            <p className="font-semibold text-muted">
              <Wallet className="mr-1.5 inline size-4 align-[-3px] text-accent-ink" aria-hidden />
              {t.market.detailTitle}
              {v.city ? ` · ${v.city.name}` : ""}
            </p>
            <p className="mt-0.5 font-bold">{formatMarket(v.market)}</p>
            <p className="mt-0.5 text-xs text-muted">
              {plural(t.market.basis, v.market.count)}. {t.market.note}
            </p>
          </div>
        )}
      </header>

      {v.risk_flags?.length ? (
        <section
          aria-labelledby="risk"
          className="space-y-3 rounded-[28px] bg-danger/8 p-5 ring-1 ring-danger/30"
        >
          <h2 id="risk" className="flex items-center gap-2 font-display text-lg font-extrabold text-danger">
            <ShieldAlert className="size-5" aria-hidden />
            {t.risk.title}
          </h2>
          <p className="text-sm font-semibold">{t.risk.intro}</p>
          <ul className="list-disc space-y-1.5 pl-5 text-sm">
            {v.risk_flags.map((flag) => (
              <li key={flag}>{t.risk.reasons[flag]}</li>
            ))}
          </ul>
          <p className="text-sm text-muted">{t.risk.tips}</p>
        </section>
      ) : null}

      <section aria-labelledby="where" className="space-y-3 rounded-[28px] bg-surface p-5 shadow-card ring-1 ring-line/60">
        <h2 id="where" className="font-display text-lg font-extrabold">
          {t.detail.where}
        </h2>
        <ul className="flex flex-col gap-2 sm:flex-row sm:flex-wrap">
          {v.sources.map((s) => (
            <li key={s.url}>
              <a
                href={s.url}
                target="_blank"
                // Площадки просят видеть, откуда пришёл трафик (у Remote OK это условие API),
                // поэтому без noreferrer, но только origin — без параметров поиска
                rel="noopener"
                referrerPolicy="origin"
                className="bg-hero flex h-12 items-center justify-center gap-2 rounded-2xl px-5 font-bold text-white shadow-card transition-transform active:scale-[0.98]"
              >
                {s.is_company_site ? t.card.onCompanySite : format(t.card.openOn, { source: t.card.sourceIn[s.source] ?? s.label })}
                <ExternalLink className="size-4" aria-hidden />
                <span className="sr-only">(откроется в новой вкладке)</span>
              </a>
            </li>
          ))}
        </ul>
        <p className="text-sm text-muted">{t.detail.respond}</p>
        <SaveButton card={v} />
      </section>

      {canTranslate && <TranslatePanel id={v.id} />}

      <section aria-labelledby="desc" className="space-y-3">
        <h2 id="desc" className="font-display text-lg font-extrabold">
          {t.detail.description}
        </h2>
        {v.description ? (
          <div className="space-y-3 text-[16px] leading-relaxed whitespace-pre-line">{v.description}</div>
        ) : (
          <p className="text-muted">{t.detail.noDescription}</p>
        )}
      </section>
    </article>
  );
}

function DetailSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      <div className="skeleton h-4 w-56" />
      <div className="skeleton h-10 w-4/5" />
      <div className="skeleton h-8 w-40" />
      <div className="skeleton h-40 w-full rounded-[28px]" />
    </div>
  );
}
