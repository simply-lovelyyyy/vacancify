import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/site";

// Только постоянные страницы: карточки вакансий живут недели и закрываются, поисковики
// находят их по ссылкам из выдачи
export default function sitemap(): MetadataRoute.Sitemap {
  return [
    { url: SITE_URL, changeFrequency: "hourly", priority: 1 },
    { url: `${SITE_URL}/feed`, changeFrequency: "hourly", priority: 0.6 },
    { url: `${SITE_URL}/privacy`, changeFrequency: "yearly", priority: 0.2 },
  ];
}
