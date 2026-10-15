import type { Metadata } from "next";
import { SavedList } from "@/components/saved-list";
import { t } from "@/i18n";

export const metadata: Metadata = { title: t.saved.title };

export default function SavedPage() {
  return (
    <div className="space-y-5 pt-6 sm:pt-10">
      <header className="space-y-1">
        <h1 className="font-display text-3xl font-extrabold">{t.saved.title}</h1>
        <p className="text-sm text-muted">{t.saved.hint}</p>
      </header>
      <SavedList />
    </div>
  );
}
