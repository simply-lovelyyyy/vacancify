"use client"; // границы ошибок — клиентские компоненты

import { t } from "@/i18n";

export default function Error({ retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <div role="alert" className="animate-rise mt-10 rounded-[28px] bg-surface px-6 py-10 text-center shadow-card ring-1 ring-line/60">
      <h2 className="font-display text-xl font-extrabold">{t.error.title}</h2>
      <p className="mx-auto mt-2 max-w-md text-muted">{t.error.body}</p>
      <button type="button" onClick={() => retry()} className="bg-hero mt-6 inline-flex h-11 items-center rounded-full px-5 font-bold text-white">
        {t.error.retry}
      </button>
    </div>
  );
}
