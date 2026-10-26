import type { MetadataRoute } from "next";
import { SITE_URL } from "@/lib/site";

export default function robots(): MetadataRoute.Robots {
  return {
    // API — данные для самого сайта, «Сохранённые» живут в браузере — индексировать нечего
    rules: { userAgent: "*", allow: "/", disallow: ["/api/", "/saved"] },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
