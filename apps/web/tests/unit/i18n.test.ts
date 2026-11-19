import { describe, expect, it } from "vitest";

import { translate } from "@/lib/i18n";
import en from "@/lib/i18n/messages/en";
import sw from "@/lib/i18n/messages/sw";

function keys(obj: object, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    typeof v === "object" && v !== null ? keys(v, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe("i18n", () => {
  it("has identical keys in Kiswahili and English", () => {
    expect(keys(en).sort()).toEqual(keys(sw).sort());
  });

  it("has no empty translations", () => {
    for (const dict of [sw, en]) {
      for (const key of keys(dict)) {
        expect(translate(dict === sw ? "sw" : "en", key).trim().length, key).toBeGreaterThan(0);
      }
    }
  });

  it("interpolates variables and defaults to Kiswahili wording", () => {
    expect(translate("sw", "dashboard.greeting", { name: "Asha" })).toBe("Habari, Asha");
    expect(translate("en", "offline.pending", { n: 3 })).toBe("3 waiting to send");
  });

  it("falls back to the key for unknown entries", () => {
    expect(translate("sw", "does.not.exist")).toBe("does.not.exist");
  });

  it("never claims safety in user-facing copy", () => {
    const text = [...keys(sw).map((k) => translate("sw", k)), ...keys(en).map((k) => translate("en", k))]
      .join("\n")
      .toLowerCase();
    for (const claim of ["aflatoxin-free", "safe to store", "guaranteed safe", "ni salama kuhifadhi"]) {
      expect(text).not.toContain(claim);
    }
  });
});
