import clsx from "clsx";
import { t } from "@/i18n";
import type { VacancyCard } from "@/lib/types";

export function VacancyBadges({ card, className }: { card: VacancyCard; className?: string }) {
  const items = [
    // предупреждение — первым, чтобы его не пропустили среди остальных меток
    ...(card.risk_flags?.length ? [{ key: "risk", label: `⚠ ${t.risk.badge}`, tone: "danger" }] : []),
    ...(card.above_market ? [{ key: "market", label: `↑ ${t.market.above}`, tone: "lime" }] : []),
    ...(card.relocation ? [{ key: "reloc", label: t.chips.relocation, tone: "lime" }] : []),
    ...card.work_format.map((v) => ({ key: `wf-${v}`, label: t.work_format[v], tone: v === "remote" ? "accent" : "plain" })),
    ...card.schedule
      .filter((v) => !(v === "rotation" && card.work_format.includes("rotation"))) // «Вахта» один раз
      .map((v) => ({ key: `s-${v}`, label: t.schedule[v], tone: "plain" })),
    ...(card.experience
      ? [{ key: "exp", label: t.experience[card.experience], tone: card.experience === "none" ? "lime" : "plain" }]
      : []),
    ...card.employment.map((v) => ({ key: `e-${v}`, label: t.employment[v], tone: "plain" })),
  ];
  if (!items.length) return null;
  return (
    <ul className={clsx("flex flex-wrap gap-1.5", className)}>
      {items.map((item) => (
        <li
          key={item.key}
          className={clsx(
            "rounded-full px-2.5 py-1 text-xs font-bold",
            item.tone === "accent" && "bg-accent-soft text-accent-ink",
            item.tone === "lime" && "bg-lime text-lime-ink",
            item.tone === "plain" && "bg-surface-2 text-muted",
            item.tone === "danger" && "bg-danger/12 text-danger ring-1 ring-danger/30",
          )}
        >
          {item.label}
        </li>
      ))}
    </ul>
  );
}
