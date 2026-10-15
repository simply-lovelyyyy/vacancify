import type { Metadata } from "next";
import { Suspense } from "react";
import { SwipeFeed } from "@/components/feed/swipe-feed";
import { t } from "@/i18n";

export const metadata: Metadata = { title: t.feed.title };

export default function FeedPage() {
  return (
    <div className="space-y-4 pt-6">
      <header className="space-y-1">
        <h1 className="font-display text-3xl font-extrabold">{t.feed.title}</h1>
        <p className="text-sm text-muted">{t.feed.hint}</p>
      </header>
      <Suspense fallback={<div className="skeleton mx-auto h-[420px] max-w-md rounded-[28px]" />}>
        <SwipeFeed />
      </Suspense>
    </div>
  );
}
