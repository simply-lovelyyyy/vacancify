import Link from "next/link";
import { t } from "@/i18n";
import { Suspense } from "react";
import { NavLinks, NavLinksView } from "./nav-links";
import { ThemeToggle } from "./theme-toggle";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-line/60 bg-bg/80 backdrop-blur-md">
      <div className="mx-auto flex h-14 w-full max-w-3xl items-center gap-3 px-4 sm:px-6">
        <Link href="/" className="group flex items-center gap-2 rounded-xl" aria-label={t.app.name}>
          <span className="bg-hero grid size-8 place-items-center rounded-[10px] font-display text-sm font-extrabold text-white shadow-card transition-transform group-hover:-rotate-6">
            vh
          </span>
          <span className="font-display text-base font-extrabold tracking-tight">{t.app.name}</span>
        </Link>
        <div className="ml-auto sm:hidden" />
        <Suspense fallback={<NavLinksView variant="desktop" pathname={null} />}>
          <NavLinks variant="desktop" />
        </Suspense>
        <ThemeToggle />
      </div>
    </header>
  );
}

export function MobileNav() {
  return (
    <Suspense fallback={<NavLinksView variant="mobile" pathname={null} />}>
      <NavLinks variant="mobile" />
    </Suspense>
  );
}
