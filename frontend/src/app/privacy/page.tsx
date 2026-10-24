import type { Metadata } from "next";
import { t } from "@/i18n";

export const metadata: Metadata = { title: t.privacy.title };

// Тот же адрес, что в User-Agent запросов к источникам (CONTACT_EMAIL бэкенда)
const CONTACT_EMAIL = "simply.l0v3lyyy@gmail.com";

export default function PrivacyPage() {
  const [before, after] = t.privacy.contact.split("{email}");
  return (
    <article className="space-y-6 pt-6 sm:pt-10">
      <header className="space-y-1">
        <h1 className="font-display text-2xl font-extrabold hyphens-auto sm:text-3xl">{t.privacy.title}</h1>
        <p className="text-sm text-muted">{t.privacy.updated}</p>
      </header>
      <p className="text-lg font-semibold">{t.privacy.intro}</p>
      {t.privacy.sections.map((section) => (
        <section key={section.title} className="space-y-2">
          <h2 className="font-display text-lg font-extrabold">{section.title}</h2>
          <ul className="list-disc space-y-1.5 pl-5 text-ink/90">
            {section.body.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
      ))}
      <p>
        {before}
        <a href={`mailto:${CONTACT_EMAIL}`} className="font-semibold text-accent-ink underline underline-offset-2">
          {CONTACT_EMAIL}
        </a>
        {after}
      </p>
    </article>
  );
}
