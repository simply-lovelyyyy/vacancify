"use client";

import { Globe, Laptop, MapPin } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { format, t } from "@/i18n";
import { getCities } from "@/lib/api";
import { DEFAULT_COUNTRY } from "@/lib/filters";
import { rememberCity } from "@/lib/store";
import type { City } from "@/lib/types";
import { Combobox, type ComboOption } from "../ui/combobox";

// Справочник небольшой — грузим один раз на вкладку
let citiesPromise: Promise<City[]> | null = null;
function loadCities(): Promise<City[]> {
  citiesPromise ??= getCities("", undefined).then((r) => (r.ok ? r.data : []));
  return citiesPromise;
}

const regionNames = new Intl.DisplayNames([t.locale], { type: "region" });
export function countryName(code: string): string {
  try {
    return regionNames.of(code) ?? code;
  } catch {
    return code;
  }
}

export function cityLabel(slug: string, country: string, cities: City[]): string {
  if (slug === "all") {
    return country === DEFAULT_COUNTRY ? t.city.all : format(t.city.allCountry, { country: countryName(country) });
  }
  if (slug === "remote") return t.city.remote;
  return cities.find((c) => c.slug === slug)?.name ?? slug;
}

// Значение опции — «slug|страна», чтобы «вся страна» знала, какая именно
const encode = (slug: string, country: string) => `${slug}|${country}`;

interface Props {
  value: string;
  country: string;
  onChange: (slug: string, country: string) => void;
}

export function CityPicker({ value, country, onChange }: Props) {
  const [cities, setCities] = useState<City[]>([]);
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    loadCities().then(setCities);
  }, []);

  const needle = text.trim().toLowerCase().replace("ё", "е");
  const matches = (label: string) => !needle || label.toLowerCase().replace("ё", "е").includes(needle);
  const foreign = [...new Set(cities.map((c) => c.country).filter((c) => c !== DEFAULT_COUNTRY))];
  const options: ComboOption[] = [
    { value: encode("all", DEFAULT_COUNTRY), label: t.city.all },
    { value: encode("remote", DEFAULT_COUNTRY), label: t.city.remote },
    ...foreign.map((code) => ({
      value: encode("all", code),
      label: format(t.city.allCountry, { country: countryName(code) }),
    })),
  ].filter((o) => matches(o.label));
  options.push(
    ...cities
      .filter((c) => !needle || c.name.toLowerCase().replace("ё", "е").startsWith(needle))
      .map((c) => ({
        value: encode(c.slug, c.country),
        label: c.name,
        hint: c.country === DEFAULT_COUNTRY ? (c.region ?? undefined) : countryName(c.country),
      })),
  );

  const Icon = value === "all" ? Globe : value === "remote" ? Laptop : MapPin;

  function close(refocus = false) {
    setEditing(false);
    setText("");
    if (refocus) requestAnimationFrame(() => buttonRef.current?.focus());
  }

  function choose(option: ComboOption | undefined) {
    close();
    if (!option) return;
    const [slug, code] = option.value.split("|");
    rememberCity(option.value);
    onChange(slug, code);
  }

  if (!editing) {
    return (
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setEditing(true)}
        aria-label={`${t.city.label}: ${cityLabel(value, country, cities)}`}
        className="flex h-12 w-full items-center gap-2 rounded-[20px] px-4 text-left text-[15px] font-bold transition-colors hover:bg-surface-2 sm:w-auto sm:max-w-64"
      >
        <Icon className="size-4 shrink-0 text-accent" aria-hidden />
        {cities.length === 0 && value !== "all" && value !== "remote" ? (
          <span className="skeleton h-4 w-20" aria-hidden /> // не показываем сырой slug, пока грузится справочник
        ) : (
          <span className="truncate">{cityLabel(value, country, cities)}</span>
        )}
      </button>
    );
  }

  return (
    <div
      className="px-3 py-1 sm:w-72"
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
        onSelect={choose}
        onSubmit={() => choose(options[0])}
      />
    </div>
  );
}
