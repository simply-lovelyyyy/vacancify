"use client";

// «Сохранить» и «Скрыть» без аккаунтов: всё в localStorage этого устройства.
// useSyncExternalStore даёт пустое состояние на сервере и реальное после гидрации — без ошибок.

import { useSyncExternalStore } from "react";
import type { VacancyCard } from "./types";

const SAVED_KEY = "vh:saved";
const HIDDEN_KEY = "vh:hidden";
const CITY_KEY = "vh:city";

type Saved = Record<string, VacancyCard>;

const listeners = new Set<() => void>();
const cache = new Map<string, unknown>();

function read<T>(key: string, fallback: T): T {
  if (cache.has(key)) return cache.get(key) as T;
  let value = fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (raw) value = JSON.parse(raw) as T;
  } catch {
    // приватный режим / битые данные — работаем с пустым состоянием
  }
  cache.set(key, value);
  return value;
}

function write(key: string, value: unknown) {
  cache.set(key, value);
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // нет места или запрещено — состояние живёт до перезагрузки
  }
  listeners.forEach((l) => l());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (e: StorageEvent) => {
    if (e.key) cache.delete(e.key); // изменения из другой вкладки
    listener();
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

const EMPTY_SAVED: Saved = {};
const EMPTY_HIDDEN: number[] = [];

export function useSaved(): Saved {
  return useSyncExternalStore(subscribe, () => read(SAVED_KEY, EMPTY_SAVED), () => EMPTY_SAVED);
}

export function useHidden(): number[] {
  return useSyncExternalStore(subscribe, () => read(HIDDEN_KEY, EMPTY_HIDDEN), () => EMPTY_HIDDEN);
}

export function toggleSaved(card: VacancyCard) {
  const saved = { ...read(SAVED_KEY, EMPTY_SAVED) };
  if (saved[card.id]) delete saved[card.id];
  else saved[card.id] = card;
  write(SAVED_KEY, saved);
}

export function setHidden(id: number, hidden: boolean) {
  const current = read(HIDDEN_KEY, EMPTY_HIDDEN);
  write(HIDDEN_KEY, hidden ? [...new Set([...current, id])] : current.filter((x) => x !== id));
}

export function clearHidden() {
  write(HIDDEN_KEY, []);
}

export function rememberCity(slug: string) {
  try {
    window.localStorage.setItem(CITY_KEY, slug);
  } catch {}
}

export function rememberedCity(): string | null {
  try {
    return window.localStorage.getItem(CITY_KEY);
  } catch {
    return null;
  }
}
