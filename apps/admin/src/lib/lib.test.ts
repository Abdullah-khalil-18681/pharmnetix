import { describe, expect, it } from "vitest";
import { formatPKR, formatRelative, initials } from "./format";
import { groupPermissions } from "./labels";
import { navSections, visibleNav } from "./nav";

describe("visibleNav", () => {
  it("shows only items the user has permission for", () => {
    const cashier = visibleNav(["pos.sell", "orders.fulfil"]).map((i) => i.to);
    expect(cashier).toEqual(["/", "/products"]);

    const owner = visibleNav([
      "users.manage",
      "audit.view",
      "suppliers.manage",
      "settings.manage",
    ]).map((i) => i.to);
    expect(owner).toEqual([
      "/",
      "/products",
      "/suppliers",
      "/users",
      "/roles",
      "/audit",
      "/settings",
    ]);
  });

  it("groups items into sections and drops empty sections", () => {
    const sections = navSections(["suppliers.manage"]).map(([name, items]) => [name, items.length]);
    expect(sections).toEqual([
      ["Overview", 1],
      ["Catalogue", 2],
    ]);
  });
});

describe("groupPermissions", () => {
  it("groups by code prefix and keeps unknown codes", () => {
    const groups = groupPermissions([
      { code: "pos.sell" },
      { code: "users.manage" },
      { code: "future.thing" },
    ]);
    expect(groups.map(([label, items]) => [label, items.map((i) => i.code)])).toEqual([
      ["Administration", ["users.manage"]],
      ["Sales & orders", ["pos.sell"]],
      ["Other", ["future.thing"]],
    ]);
  });
});

describe("format helpers", () => {
  it("builds initials", () => {
    expect(initials("Sara Khan")).toBe("SK");
    expect(initials("  owner ")).toBe("O");
    expect(initials("")).toBe("?");
  });

  it("formats relative times", () => {
    const now = new Date("2026-11-28T10:00:00Z");
    expect(formatRelative("2026-11-28T09:55:00Z", now)).toBe("5 minutes ago");
    expect(formatRelative(null, now)).toBe("Never");
  });

  it("formats rupees from decimal strings", () => {
    expect(formatPKR("1234.5")).toBe("Rs 1,234.50");
    expect(formatPKR(null)).toBe("—");
  });
});
