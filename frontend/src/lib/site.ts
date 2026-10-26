// Публичный адрес сайта: абсолютные ссылки в метаданных (Open Graph), robots.txt и sitemap.
// Задаётся при сборке (SITE_URL; в продакшене docker-compose.prod.yml подставляет https://DOMAIN).
export const SITE_URL = (process.env.SITE_URL ?? "http://localhost:3000").replace(/\/$/, "");
