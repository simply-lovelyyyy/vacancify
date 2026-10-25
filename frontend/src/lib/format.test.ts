import { describe, expect, it } from "vitest";
import { plural } from "@/i18n";
import { ru } from "@/i18n/ru";
import { formatMarket, formatSalary, relativeDate, salaryNote } from "./format";

const nbsp = (s: string | null) => s?.replace(/[  ]/g, " ");

describe("formatSalary", () => {
  it("вилка, «от», «до», одна сумма и неизвестная зарплата", () => {
    expect(nbsp(formatSalary({ from: 52000, to: 68000, currency: "RUB", gross: null, period: null }))).toBe("52 000 – 68 000 ₽");
    expect(nbsp(formatSalary({ from: 52000, to: null, currency: "RUB", gross: true, period: null }))).toBe("от 52 000 ₽");
    expect(nbsp(formatSalary({ from: null, to: 90000, currency: "USD", gross: null, period: null }))).toBe("до 90 000 $");
    expect(nbsp(formatSalary({ from: 60000, to: 60000, currency: "RUB", gross: null, period: null }))).toBe("60 000 ₽");
    expect(formatSalary(null)).toBeNull();
  });

  it("подпись периода и налогов", () => {
    expect(salaryNote({ from: 300, to: 400, currency: "RUB", gross: false, period: "hour" })).toBe("в час · на руки");
    expect(salaryNote({ from: 9e4, to: null, currency: "USD", gross: null, period: "year" })).toBe("в год");
    expect(salaryNote({ from: 9e4, to: null, currency: "RUB", gross: null, period: "month" })).toBeNull();
  });
});

describe("plural", () => {
  it("русские формы", () => {
    expect(plural(ru.results.found, 1)).toBe("Нашли 1 вакансию");
    expect(plural(ru.results.found, 3)).toBe("Нашли 3 вакансии");
    expect(plural(ru.results.found, 11)).toBe("Нашли 11 вакансий");
    expect(nbsp(plural(ru.results.found, 1021))).toBe("Нашли 1 021 вакансию");
  });
});

describe("relativeDate", () => {
  const now = new Date(2026, 9, 15, 15, 0);
  it("сегодня, вчера, дни, дата", () => {
    expect(relativeDate(new Date(2026, 9, 15, 9, 0).toISOString(), now)).toBe("сегодня");
    expect(relativeDate(new Date(2026, 9, 14, 23, 0).toISOString(), now)).toBe("вчера");
    expect(relativeDate(new Date(2026, 9, 12, 12, 0).toISOString(), now)).toBe("3 дня назад");
    expect(relativeDate(new Date(2026, 8, 1, 12, 0).toISOString(), now)).toBe("1 сентября");
    expect(relativeDate(new Date(2025, 11, 31, 12, 0).toISOString(), now)).toBe("31 декабря 2025 г.");
  });
});

describe("formatMarket", () => {
  // Intl ставит неразрывные пробелы — сравниваем без различия видов пробелов
  const flat = (s: string) => s.replace(/\s/g, " ");
  it("диапазон и медиана, а без разброса — «около»", () => {
    expect(flat(formatMarket({ count: 20, p25: 58_000, median: 60_000, p75: 87_000 }))).toBe(
      "Обычно 58 тыс. ₽ – 87 тыс. ₽ · медиана 60 тыс. ₽",
    );
    expect(flat(formatMarket({ count: 90, p25: 60_000, median: 60_000, p75: 60_000 }))).toBe("Обычно около 60 тыс. ₽");
  });
});
