import { describe, expect, it } from "vitest";
import { activeFilterCount, clearFilters, isChipActive, parseFilters, QUICK_CHIPS, toggle, toggleChip, toSearchParams } from "./filters";

describe("parseFilters", () => {
  it("без параметров — город по умолчанию и пустые фильтры", () => {
    const f = parseFilters(new URLSearchParams(""));
    expect(f).toMatchObject({ city: "moscow", country: "RU", q: "", schedule: [], sort: "fresh", salary_from: null, relocation: false });
  });

  it("понимает повторы, [] и запятые; пустые и неизвестные значения отбрасывает", () => {
    const f = parseFilters(
      new URLSearchParams("city=kazan&schedule=shift&schedule[]=rotation&work_format=remote,,hybrid&experience=bogus&salary_from=&sort=nope"),
    );
    expect(f.schedule).toEqual(["rotation", "shift"]);
    expect(f.work_format).toEqual(["hybrid", "remote"]);
    expect(f.experience).toEqual([]);
    expect(f.salary_from).toBeNull();
    expect(f.sort).toBe("fresh");
  });

  it("принимает объект searchParams из Next", () => {
    const f = parseFilters({ city: "spb", schedule: ["shift", "side_job"], salary_from: "80 000" });
    expect(f).toMatchObject({ city: "spb", schedule: ["shift", "side_job"], salary_from: 80000 });
  });
});

describe("toSearchParams", () => {
  it("туда-обратно без потерь, стабильный порядок, без пустых полей", () => {
    const f = parseFilters(new URLSearchParams("city=kazan&q=бариста&schedule=side_job&schedule=shift&salary_from=50000&sort=salary"));
    const qs = toSearchParams(f).toString();
    expect(qs).toBe("city=kazan&q=%D0%B1%D0%B0%D1%80%D0%B8%D1%81%D1%82%D0%B0&schedule=shift&schedule=side_job&salary_from=50000&sort=salary");
    expect(parseFilters(new URLSearchParams(qs))).toEqual(f);
  });
});

describe("toggle / count / clear", () => {
  it("чипы включаются и выключаются, город и текст не трогаются при сбросе", () => {
    let f = parseFilters(new URLSearchParams("city=kazan&q=курьер"));
    f = toggle(f, "work_format", "remote");
    f = toggle(f, "schedule", "rotation");
    expect(activeFilterCount(f)).toBe(2);
    f = toggle(f, "work_format", "remote");
    expect(f.work_format).toEqual([]);
    const cleared = clearFilters({ ...f, salary_from: 1000 });
    expect(activeFilterCount(cleared)).toBe(0);
    expect(cleared).toMatchObject({ city: "kazan", q: "курьер" });
  });
});

describe("страна и релокация", () => {
  it("вся страна за рубежом и флаг релокации переживают URL", () => {
    const f = parseFilters(new URLSearchParams("city=all&country=us&relocation=true"));
    expect(f).toMatchObject({ city: "all", country: "US", relocation: true });
    expect(toSearchParams(f).toString()).toBe("city=all&country=US&relocation=true");
    expect(toSearchParams(parseFilters(new URLSearchParams("city=kazan"))).toString()).toBe("city=kazan");
  });

  it("чип релокации переключает флаг и считается фильтром", () => {
    const chip = QUICK_CHIPS.find((c) => c.id === "relocation")!;
    const on = toggleChip(parseFilters(new URLSearchParams("city=berlin&country=DE")), chip);
    expect(isChipActive(on, chip)).toBe(true);
    expect(activeFilterCount(on)).toBe(1);
    expect(clearFilters(on).relocation).toBe(false);
  });
});
