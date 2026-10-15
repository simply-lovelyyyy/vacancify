"use client";

import { useEffect } from "react";

// Регистрируем только в продакшене: в dev service worker мешает горячей перезагрузке
export function ServiceWorker() {
  useEffect(() => {
    if (process.env.NODE_ENV !== "production" || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
  }, []);
  return null;
}
