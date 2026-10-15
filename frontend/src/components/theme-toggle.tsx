"use client";

import { Moon, Sun } from "lucide-react";
import { t } from "@/i18n";

function currentTheme(): "light" | "dark" {
  const explicit = document.documentElement.getAttribute("data-theme");
  if (explicit === "light" || explicit === "dark") return explicit;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function ThemeToggle() {
  function toggle() {
    const next = currentTheme() === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem("vh:theme", next);
    } catch {}
  }

  // Иконка зависит от темы через CSS, а не от состояния React: так нет рассинхрона при гидрации
  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={t.nav.theme}
      title={t.nav.theme}
      className="grid size-10 shrink-0 place-items-center rounded-xl text-muted transition-colors hover:bg-surface-2 hover:text-ink"
    >
      <Sun className="theme-icon-dark size-5" aria-hidden />
      <Moon className="theme-icon-light size-5" aria-hidden />
    </button>
  );
}
