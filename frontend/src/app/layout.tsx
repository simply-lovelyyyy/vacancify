import type { Metadata, Viewport } from "next";
import { Manrope, Unbounded } from "next/font/google";
import { MobileNav, SiteHeader } from "@/components/site-header";
import { ServiceWorker } from "@/components/service-worker";
import { SiteFooter } from "@/components/site-footer";
import { locale, t } from "@/i18n";
import { SITE_URL } from "@/lib/site";
import "./globals.css";

const manrope = Manrope({ variable: "--font-manrope", subsets: ["latin", "cyrillic"] });
const unbounded = Unbounded({
  variable: "--font-unbounded",
  subsets: ["latin", "cyrillic"],
  weight: ["600", "800"],
});

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: `${t.app.name} — ${t.app.tagline}`, template: `%s · ${t.app.name}` },
  description: t.app.description,
  // картинка — app/opengraph-image.png (Next подставляет её сам)
  openGraph: {
    type: "website",
    siteName: t.app.name,
    locale: t.locale.replace("-", "_"),
    title: `${t.app.name} — ${t.app.tagline}`,
    description: t.app.description,
  },
  twitter: { card: "summary_large_image" },
  applicationName: t.app.name,
  appleWebApp: { capable: true, title: t.app.name, statusBarStyle: "black-translucent" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f7f5f2" },
    { media: "(prefers-color-scheme: dark)", color: "#0d0b12" },
  ],
};

// Выбранная вручную тема ставится до первой отрисовки — без мигания
// (node_modules/next/dist/docs/01-app/02-guides/preventing-flash-before-hydration.md).
const themeScript = `(function(){try{var t=localStorage.getItem("vh:theme");if(t==="light"||t==="dark")document.documentElement.setAttribute("data-theme",t)}catch(e){}})()`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang={locale} className={`${manrope.variable} ${unbounded.variable} h-full antialiased`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      {/* overflow-x-clip: улетающие карточки ленты не расширяют страницу (clip, а не hidden — sticky-шапка продолжает работать) */}
      <body className="flex min-h-full flex-col overflow-x-clip">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-xl focus:bg-surface focus:px-4 focus:py-2"
        >
          К содержимому
        </a>
        <SiteHeader />
        <main id="main" className="mx-auto w-full max-w-3xl flex-1 px-4 pb-6 sm:px-6">
          {children}
        </main>
        <SiteFooter />
        <MobileNav />
        <ServiceWorker />
      </body>
    </html>
  );
}
