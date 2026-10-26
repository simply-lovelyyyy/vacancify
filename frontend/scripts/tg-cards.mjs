// Картинки к уведомлениям Telegram-бота в стиле сайта (градиент hero, Unbounded, лайм).
// Рендер — next/og (Satori + Resvg), тот же, что у OG-картинок Next.js.
//
//   FONTS_DIR=<папка с Unbounded-800.ttf, Manrope-600.ttf, Manrope-800.ttf> \
//     node scripts/tg-cards.mjs ../backend/app/bot/assets
//
// Шрифты — с Google Fonts (OFL): https://fonts.google.com/specimen/Unbounded и /Manrope.
// В репозиторий кладём только готовые PNG — бот выбирает одну наугад к каждому уведомлению.
// Там же avatar.png — аватарка бота и welcome.png — картинка приветствия (640×360, блок
// «What can this bot do?»); обе загружаются вручную в @BotFather.
// Bot API принимает аватарку только в JPG: после генерации
//   sips -s format jpeg ../backend/app/bot/assets/avatar.png --out ../backend/app/bot/assets/avatar.jpg
// (macOS; на Linux — любая конвертация PNG → JPG), затем `make bot-setup`.
// Заодно — иконки сайта и PWA (public/icon-*.png, src/app/icon.png, src/app/apple-icon.png)
// и превью ссылок src/app/opengraph-image.png (1200×630).

import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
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
        "vf",
      ),
      h(
        "div",
        { style: { display: "flex", flexDirection: "column" } },
        h("div", { style: { fontFamily: "Unbounded", fontSize: 30, color: t.title } }, "Vacancify"),
        h("div", { style: { fontSize: 24, fontWeight: 600, color: t.text } }, "Все вакансии в одном окне"),
      ),
    ),
  );
}

// Аватарка: Telegram обрезает её по кругу, поэтому всё важное — в центре
function avatar() {
  return h(
    "div",
    {
      style: {
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        backgroundImage: HERO,
        position: "relative",
        overflow: "hidden",
      },
    },
    h("div", { style: { position: "absolute", display: "flex", width: 360, height: 360, borderRadius: 9999, left: -120, top: -140, backgroundColor: "rgba(255,255,255,0.14)" } }),
    h("div", { style: { position: "absolute", display: "flex", width: 260, height: 260, borderRadius: 9999, right: -90, bottom: -100, backgroundColor: "rgba(200,245,58,0.3)" } }),
    h(
      "div",
      { style: { display: "flex", position: "relative", transform: "rotate(-6deg)" } },
      h("div", { style: { display: "flex", fontFamily: "Unbounded", fontSize: 260, color: "#ffffff", letterSpacing: -12, lineHeight: 1 } }, "vf"),
      // «новое уведомление» — лаймовая точка с обводкой цвета градиента
      h("div", {
        style: {
          position: "absolute",
          display: "flex",
          width: 84,
          height: 84,
          borderRadius: 9999,
          right: -96,
          top: -34,
          backgroundColor: LIME,
          border: "10px solid #c13cff",
        },
      }),
    ),
  );
}

// Приветствие: 640×360 — размер, который просит BotFather для «Welcome Picture»
function welcome() {
  const pill = (text) =>
    h(
      "div",
      {
        style: {
          display: "flex",
          alignItems: "center",
          gap: 8,
          padding: "7px 14px",
          borderRadius: 9999,
          backgroundColor: "rgba(255,255,255,0.18)",
          color: "#ffffff",
          fontSize: 16,
          fontWeight: 800,
        },
      },
      h("div", { style: { display: "flex", width: 8, height: 8, borderRadius: 9999, backgroundColor: LIME } }),
      text,
    );
  return h(
    "div",
    {
      style: {
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        padding: "34px 40px",
        backgroundImage: HERO,
        position: "relative",
        overflow: "hidden",
        fontFamily: "Manrope",
      },
    },
    h("div", { style: { position: "absolute", display: "flex", width: 260, height: 260, borderRadius: 9999, right: -70, top: -90, backgroundColor: "rgba(255,255,255,0.14)" } }),
    h("div", { style: { position: "absolute", display: "flex", width: 130, height: 130, borderRadius: 9999, right: 90, bottom: -50, backgroundColor: "rgba(200,245,58,0.35)" } }),
    h(
      "div",
      { style: { display: "flex", alignItems: "center", gap: 12 } },
      h(
        "div",
        {
          style: {
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            width: 40,
            height: 40,
            borderRadius: 12,
            backgroundColor: "#ffffff",
            color: "#6b3cff",
            fontFamily: "Unbounded",
            fontSize: 16,
          },
        },
        "vf",
      ),
      h("div", { style: { display: "flex", fontFamily: "Unbounded", fontSize: 20, color: "#ffffff" } }, "Vacancify"),
    ),
    h(
      "div",
      { style: { display: "flex", flexDirection: "column", gap: 6 } },
      h("div", { style: { display: "flex", fontFamily: "Unbounded", fontSize: 44, lineHeight: 1.05, letterSpacing: -1, color: "#ffffff" } }, "Вакансии сами"),
      h("div", { style: { display: "flex", fontFamily: "Unbounded", fontSize: 44, lineHeight: 1.05, letterSpacing: -1, color: LIME } }, "придут к тебе"),
    ),
    h("div", { style: { display: "flex", gap: 10 } }, pill("новое по твоему поиску"), pill("раз в час"), pill("без спама")),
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

const avatarPng = Buffer.from(
  await new ImageResponse(avatar(), { width: 640, height: 640, fonts }).arrayBuffer(),
);
await writeFile(join(outDir, "avatar.png"), avatarPng);
console.log(`avatar.png: ${(avatarPng.length / 1024).toFixed(0)} KB`);

const welcomePng = Buffer.from(
  await new ImageResponse(welcome(), { width: 640, height: 360, fonts }).arrayBuffer(),
);
await writeFile(join(outDir, "welcome.png"), welcomePng);
console.log(`welcome.png: ${(welcomePng.length / 1024).toFixed(0)} KB`);

// Иконки приложения: «vf» на градиенте. rounded — со скруглёнными углами (вкладка браузера,
// обычная иконка PWA), full — квадрат без скругления (iOS и maskable скругляют сами;
// у maskable буквы мельче — в безопасной зоне 80 %)
const frontendDir = join(dirname(fileURLToPath(import.meta.url)), "..");
const ICONS = [
  { file: "public/icon-192.png", size: 192, shape: "rounded", scale: 0.42 },
  { file: "public/icon-512.png", size: 512, shape: "rounded", scale: 0.42 },
  { file: "public/icon-maskable-512.png", size: 512, shape: "full", scale: 0.32 },
  { file: "src/app/icon.png", size: 64, shape: "rounded", scale: 0.46 },
  { file: "src/app/apple-icon.png", size: 180, shape: "full", scale: 0.42 },
];

function appIcon({ size, shape, scale }) {
  return h(
    "div",
    {
      style: {
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        backgroundImage: HERO,
        borderRadius: shape === "rounded" ? size * 0.22 : 0,
      },
    },
    h(
      "div",
      { style: { display: "flex", fontFamily: "Unbounded", fontSize: size * scale, color: "#ffffff", letterSpacing: -size * scale * 0.04 } },
      "vf",
    ),
  );
}

for (const icon of ICONS) {
  const png = Buffer.from(
    await new ImageResponse(appIcon(icon), { width: icon.size, height: icon.size, fonts }).arrayBuffer(),
  );
  await writeFile(join(frontendDir, icon.file), png);
  console.log(`${icon.file}: ${(png.length / 1024).toFixed(0)} KB`);
}

// Превью ссылок (Open Graph): то, что видно, когда ссылкой на сайт делятся в мессенджере
function ogImage() {
  const pill = (text) =>
    h(
      "div",
      {
        style: {
          display: "flex",
          alignItems: "center",
          gap: 12,
          padding: "12px 24px",
          borderRadius: 9999,
          backgroundColor: "rgba(255,255,255,0.18)",
          color: "#ffffff",
          fontSize: 28,
          fontWeight: 800,
        },
      },
      h("div", { style: { display: "flex", width: 12, height: 12, borderRadius: 9999, backgroundColor: LIME } }),
      text,
    );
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
        backgroundImage: HERO,
        position: "relative",
        overflow: "hidden",
        fontFamily: "Manrope",
      },
    },
    ...BLOBS.hero.map((style) => h("div", { style: { position: "absolute", borderRadius: 9999, display: "flex", ...style } })),
    h(
      "div",
      { style: { display: "flex", alignItems: "center", gap: 20 } },
      h(
        "div",
        {
          style: {
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            width: 76,
            height: 76,
            borderRadius: 22,
            backgroundColor: "#ffffff",
            color: "#6b3cff",
            fontFamily: "Unbounded",
            fontSize: 30,
          },
        },
        "vf",
      ),
      h("div", { style: { display: "flex", fontFamily: "Unbounded", fontSize: 40, color: "#ffffff" } }, "Vacancify"),
    ),
    h(
      "div",
      { style: { display: "flex", flexDirection: "column", gap: 8 } },
      h("div", { style: { display: "flex", fontFamily: "Unbounded", fontSize: 84, lineHeight: 1.05, letterSpacing: -2, color: "#ffffff" } }, "Все вакансии"),
      h("div", { style: { display: "flex", fontFamily: "Unbounded", fontSize: 84, lineHeight: 1.05, letterSpacing: -2, color: LIME } }, "в одном окне"),
    ),
    h("div", { style: { display: "flex", gap: 16 } }, pill("Россия"), pill("зарубежье"), pill("удалёнка"), pill("без дублей")),
  );
}

const ogPng = Buffer.from(
  await new ImageResponse(ogImage(), { width: 1200, height: 630, fonts }).arrayBuffer(),
);
await writeFile(join(frontendDir, "src/app/opengraph-image.png"), ogPng);
console.log(`src/app/opengraph-image.png: ${(ogPng.length / 1024).toFixed(0)} KB`);
