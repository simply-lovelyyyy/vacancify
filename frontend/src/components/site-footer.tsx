import Link from "next/link";
import { t } from "@/i18n";

export function SiteFooter() {
  return (
    // pb-28 на мобилке — над нижней панелью навигации
    <footer className="mx-auto w-full max-w-3xl px-4 pt-6 pb-28 text-xs text-muted sm:px-6 sm:pb-8">
      <div className="flex flex-col gap-2 border-t border-line/60 pt-4 sm:flex-row sm:items-center sm:justify-between">
        <p>{t.footer.note}</p>
        <Link href="/privacy" className="font-semibold underline-offset-2 hover:text-ink hover:underline">
          {t.footer.privacy}
        </Link>
      </div>
    </footer>
  );
}
