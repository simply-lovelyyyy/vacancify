// Картинки к уведомлениям Telegram-бота в стиле сайта (градиент hero, Unbounded, лайм).
// Рендер — next/og (Satori + Resvg), тот же, что у OG-картинок Next.js.
//
//   FONTS_DIR=<папка с Unbounded-800.ttf, Manrope-600.ttf, Manrope-800.ttf> \
//     node scripts/tg-cards.mjs ../backend/app/bot/assets
//
// Шрифты — с Google Fonts (OFL): https://fonts.google.com/specimen/Unbounded и /Manrope.
// В репозиторий кладём только готовые PNG — бот выбирает одну наугад к каждому уведомлению.

import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { createElement as h } from "react";
import { ImageResponse } from "next/og.js"; // ESM: у next нет exports-карты, нужен .js

const fontsDir = process.env.FONTS_DIR;
const outDir = process.argv[2];
if (!fontsDir || !outDir) {
  console.error("usage: FONTS_DIR=… node scripts/tg-cards.mjs <out dir>");
  process.exit(1);
}

const HERO = "linear-gradient(120deg, #6b3cff 0%, #c13cff 45%, #ff4d8d 75%, #ff9a3c 100%)";
const INK = "#15121c";
const LIME = "#c8f53a";

// Тон сайта: на «ты», без родовых окончаний («ты искал/искала» не пишем)
const CARDS = [
  { file: "card-1.png", title: "Может, это знак?", chip: "новые вакансии", theme: "hero" },
  { file: "card-2.png", title: "Возможно, это то самое", chip: "свежее по твоему поиску", theme: "night" },
  { file: "card-3.png", title: "Смотри, что нашлось", chip: "только что появилось", theme: "lime" },
];

const THEMES = {
  hero: { bg: HERO, title: "#ffffff", text: "rgba(255,255,255,0.85)", chipBg: LIME, chipText: INK, logoBg: "#ffffff", logoText: "#6b3cff" },
  night: { bg: "#0d0b12", title: LIME, text: "rgba(244,241,250,0.75)", chipBg: "#2a2145", chipText: "#b39cff", logoBg: HERO, logoText: "#ffffff" },
  lime: { bg: LIME, title: INK, text: "rgba(21,18,28,0.7)", chipBg: INK, chipText: LIME, logoBg: HERO, logoText: "#ffffff" },
};

// Satori не принимает undefined в стилях: градиент — backgroundImage, цвет — backgroundColor
const fill = (value) =>
  value.startsWith("linear") ? { backgroundImage: value } : { backgroundColor: value };

const BLOBS = {
  hero: [
    { width: 420, height: 420, right: -120, top: -140, backgroundColor: "rgba(255,255,255,0.14)" },
    { width: 220, height: 220, right: 160, bottom: -90, backgroundColor: "rgba(200,245,58,0.35)" },
  ],
  night: [
    { width: 520, height: 520, right: -160, top: -200, backgroundImage: HERO, opacity: 0.55 },
    { width: 72, height: 72, right: 300, bottom: 110, backgroundColor: LIME },
  ],
  lime: [
    { width: 460, height: 460, right: -150, bottom: -220, backgroundImage: HERO },
    { width: 120, height: 120, right: 300, top: 70, backgroundColor: "rgba(21,18,28,0.08)" },
  ],
};

function card({ title, chip, theme }) {
  const t = THEMES[theme];
  const blob = (style) =>
    h("div", { style: { position: "absolute", borderRadius: 9999, display: "flex", ...style } });
  return h(
    "div",
    {
      style: {
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        padding: "64px 72px",
        ...fill(t.bg),
        position: "relative",
        overflow: "hidden",
        fontFamily: "Manrope",
      },
    },
    // декоративные круги — как «пузыри» на сайте
    ...BLOBS[theme].map((style) => blob(style)),
    h(
      "div",
      {
        style: {
          display: "flex",
          alignSelf: "flex-start",
          alignItems: "center",
          gap: 12,
          padding: "12px 24px",
          borderRadius: 9999,
          backgroundColor: t.chipBg,
          color: t.chipText,
          fontSize: 28,
          fontWeight: 800,
        },
      },
      h("div", { style: { width: 14, height: 14, borderRadius: 9999, backgroundColor: t.chipText, display: "flex" } }),
      chip,
    ),
    h(
      "div",
      {
        style: {
          display: "flex",
          fontFamily: "Unbounded",
          fontSize: 92,
          lineHeight: 1.05,
          letterSpacing: -2,
          color: t.title,
          maxWidth: 900,
        },
      },
      title,
    ),
    h(
      "div",
      { style: { display: "flex", alignItems: "center", gap: 18 } },
      h(
        "div",
        {
          style: {
            width: 64,
            height: 64,
            borderRadius: 20,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            ...fill(t.logoBg),
            color: t.logoText,
            fontFamily: "Unbounded",
            fontSize: 26,
          },
        },
        "vh",
      ),
      h(
        "div",
        { style: { display: "flex", flexDirection: "column" } },
        h("div", { style: { fontFamily: "Unbounded", fontSize: 30, color: t.title } }, "VacancyHub"),
        h("div", { style: { fontSize: 24, fontWeight: 600, color: t.text } }, "Все вакансии в одном окне"),
      ),
    ),
  );
}

const fonts = [
  { name: "Unbounded", data: await readFile(join(fontsDir, "Unbounded-800.ttf")), weight: 800, style: "normal" },
  { name: "Manrope", data: await readFile(join(fontsDir, "Manrope-600.ttf")), weight: 600, style: "normal" },
  { name: "Manrope", data: await readFile(join(fontsDir, "Manrope-800.ttf")), weight: 800, style: "normal" },
];

await mkdir(outDir, { recursive: true });
for (const c of CARDS) {
  const image = new ImageResponse(card(c), { width: 1200, height: 630, fonts });
  const png = Buffer.from(await image.arrayBuffer());
  await writeFile(join(outDir, c.file), png);
  console.log(`${c.file}: ${(png.length / 1024).toFixed(0)} KB`);
}
