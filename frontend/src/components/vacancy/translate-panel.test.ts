import { describe, expect, it } from "vitest";
import { looksRussian } from "./translate-panel";

describe("looksRussian", () => {
  it("не предлагает перевод русских и коротких текстов", () => {
    expect(looksRussian("Ищем бариста в кофейню на Баумана, график 2/2, обучение за счёт компании.")).toBe(true);
    expect(looksRussian("Barista")).toBe(true);
    expect(looksRussian(null)).toBe(true);
  });

  it("предлагает перевод для иностранных описаний", () => {
    expect(looksRussian("Wir suchen eine motivierte Barista (m/w/d) für unser Café in Berlin-Mitte.")).toBe(false);
    expect(looksRussian("We are looking for a Python developer to join our remote team in Europe.")).toBe(false);
  });
});
