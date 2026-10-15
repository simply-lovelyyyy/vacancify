"use client";

import clsx from "clsx";
import { Heart, Layers, Search } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { t } from "@/i18n";
import { useSaved } from "@/lib/store";

const LINKS = [
  { href: "/", label: t.nav.search, icon: Search },
  { href: "/feed", label: t.nav.feed, icon: Layers },
  { href: "/saved", label: t.nav.saved, icon: Heart },
] as const;

type Variant = "desktop" | "mobile";

export function NavLinks({ variant }: { variant: Variant }) {
  return <NavLinksView variant={variant} pathname={usePathname()} />;
}

/**
 * Без pathname (пока URL не известен при пререндере) — та же навигация без подсветки.
 * Мобильная панель рендерится вне шапки: backdrop-filter шапки сделал бы её контейнером
 * для position: fixed, и «нижняя» панель прилипла бы к шапке.
 */
export function NavLinksView({ pathname, variant }: { pathname: string | null; variant: Variant }) {
  const savedCount = Object.keys(useSaved()).length;

  const items = LINKS.map(({ href, label, icon: Icon }) => {
    const active = pathname !== null && (href === "/" ? pathname === "/" : pathname.startsWith(href));
    const badge = href === "/saved" && savedCount > 0 ? savedCount : null;
    return { href, label, Icon, active, badge };
  });

  if (variant === "desktop") {
    return (
      <nav aria-label="Основная навигация" className="ml-auto hidden items-center gap-1 sm:flex">
        {items.map(({ href, label, Icon, active, badge }) => (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={clsx(
              "relative flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm font-semibold transition-colors",
              active ? "bg-accent-soft text-accent-ink" : "text-muted hover:bg-surface-2 hover:text-ink",
            )}
          >
            <Icon className="size-4" aria-hidden />
            {label}
            {badge && <Badge n={badge} />}
          </Link>
        ))}
      </nav>
    );
  }

  return (
    // Мобилка: снизу, под большой палец
    <nav
        aria-label="Основная навигация"
        className="fixed inset-x-0 bottom-0 z-30 border-t border-line bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md sm:hidden"
      >
        <ul className="grid grid-cols-3">
          {items.map(({ href, label, Icon, active, badge }) => (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={clsx(
                  "relative flex flex-col items-center gap-0.5 py-2.5 text-[11px] font-semibold",
                  active ? "text-accent-ink" : "text-muted",
                )}
              >
                <Icon className={clsx("size-5", active && "animate-pop")} aria-hidden />
                {label}
                {badge && (
                  <span className="absolute top-1.5 left-1/2 ml-2">
                    <Badge n={badge} />
                  </span>
                )}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
  );
}

function Badge({ n }: { n: number }) {
  return (
    <span className="grid h-4 min-w-4 place-items-center rounded-full bg-pink px-1 text-[10px] leading-none font-bold text-white">
      {n > 99 ? "99+" : n}
    </span>
  );
}
