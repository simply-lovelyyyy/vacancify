"use client";

import { Globe, Laptop, MapPin } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { t } from "@/i18n";
import { getCities } from "@/lib/api";
import { rememberCity } from "@/lib/store";
import type { City } from "@/lib/types";
import { Combobox, type ComboOption } from "../ui/combobox";

const SPECIAL: ComboOption[] = [
  { value: "all", label: t.city.all },
  { value: "remote", label: t.city.remote },
];

// Справочник небольшой — грузим один раз на вкладку
let citiesPromise: Promise<City[]> | null = null;
function loadCities(): Promise<City[]> {
  citiesPromise ??= getCities("", undefined).then((r) => (r.ok ? r.data : []));
  return citiesPromise;
}

export function cityLabel(slug: string, cities: City[]): string {
  if (slug === "all") return t.city.all;
  if (slug === "remote") return t.city.remote;
  return cities.find((c) => c.slug === slug)?.name ?? slug;
}

export function CityPicker({ value, onChange }: { value: string; onChange: (slug: string) => void }) {
  const [cities, setCities] = useState<City[]>([]);
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    loadCities().then(setCities);
  }, []);

  const needle = text.trim().toLowerCase().replace("ё", "е");
  const options: ComboOption[] = [
    ...SPECIAL.filter((o) => !needle || o.label.toLowerCase().includes(needle)),
    ...cities
      .filter((c) => !needle || c.name.toLowerCase().replace("ё", "е").startsWith(needle))
      .map((c) => ({ value: c.slug, label: c.name, hint: c.region ?? undefined })),
  ];

  const Icon = value === "all" ? Globe : value === "remote" ? Laptop : MapPin;

  if (!editing) {
    return (
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setEditing(true)}
        aria-label={`${t.city.label}: ${cityLabel(value, cities)}`}
        className="flex h-12 w-full items-center gap-2 rounded-[20px] px-4 text-left text-[15px] font-bold transition-colors hover:bg-surface-2 sm:w-auto sm:max-w-56"
      >
        <Icon className="size-4 shrink-0 text-accent" aria-hidden />
        {cities.length === 0 && value !== "all" && value !== "remote" ? (
          <span className="skeleton h-4 w-20" aria-hidden /> // не показываем сырой slug, пока грузится справочник
        ) : (
          <span className="truncate">{cityLabel(value, cities)}</span>
        )}
      </button>
    );
  }

  function close(refocus = false) {
    setEditing(false);
    setText("");
    if (refocus) requestAnimationFrame(() => buttonRef.current?.focus());
  }

  return (
    <div
      className="px-3 py-1 sm:w-64"
      onKeyDown={(e) => e.key === "Escape" && close(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setTimeout(() => close(), 150);
      }}
    >
      <Combobox
        label={t.city.label}
        value={text}
        autoFocus
        onInput={setText}
        options={options}
        emptyText={t.city.notFound}
        placeholder={t.city.placeholder}
        icon={<MapPin className="size-4 shrink-0 text-accent" aria-hidden />}
        inputClassName="h-10 text-[15px] font-semibold"
        onSelect={(o) => {
          rememberCity(o.value);
          setEditing(false);
          setText("");
          onChange(o.value);
        }}
        onSubmit={() => {
          if (options[0]) {
            rememberCity(options[0].value);
            onChange(options[0].value);
          }
          setEditing(false);
          setText("");
        }}
      />
    </div>
  );
}
