import type { MetadataRoute } from "next";
import { t } from "@/i18n";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: `${t.app.name} — ${t.app.tagline}`,
    short_name: t.app.name,
    description: t.app.description,
    start_url: "/",
    display: "standalone",
    background_color: "#f7f5f2",
    theme_color: "#6b3cff",
    lang: "ru",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
    shortcuts: [
      { name: t.nav.saved, url: "/saved" },
      { name: t.feed.title, url: "/feed" },
    ],
  };
}
