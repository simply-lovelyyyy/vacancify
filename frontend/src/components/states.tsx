import Link from "next/link";
import { t } from "@/i18n";

export function ErrorState({
  title,
  body,
  retryHref,
  backHref,
}: {
  title: string;
  body: string;
  retryHref?: string;
  backHref?: string;
}) {
  return (
    <div role="alert" className="animate-rise rounded-[28px] bg-surface px-6 py-10 text-center shadow-card ring-1 ring-line/60">
      <p className="text-5xl" aria-hidden>
        🛠️
      </p>
      <h2 className="mt-4 font-display text-xl font-extrabold">{title}</h2>
      <p className="mx-auto mt-2 max-w-md text-muted">{body}</p>
      <div className="mt-6 flex flex-wrap justify-center gap-2">
        {retryHref && (
          // обычная ссылка, а не <Link>: полная перезагрузка заново спросит сервер
          <a href={retryHref} className="bg-hero inline-flex h-11 items-center rounded-full px-5 font-bold text-white">
            {t.error.retry}
          </a>
        )}
        {backHref && (
          <Link href={backHref} className="inline-flex h-11 items-center rounded-full bg-surface-2 px-5 font-bold">
            {t.error.backToSearch}
          </Link>
        )}
      </div>
    </div>
  );
}
