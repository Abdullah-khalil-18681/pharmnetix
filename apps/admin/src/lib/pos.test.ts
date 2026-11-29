import { describe, expect, it } from "vitest";
import { addItem, type CartItem, cashSuggestions, changeDue, EMPTY_CART, toCart } from "./pos";

const item = (over: Partial<CartItem> = {}): CartItem => ({
  key: "a",
  product_id: 1,
  name: "Panadol 500 mg",
  base_unit: "tablet",
  units: [
    { unit: "tablet", factor: 1, price: "1.40" },
    { unit: "strip", factor: 10, price: "14.00" },
  ],
  unit: "strip",
  qty: 1,
  discount: "",
  is_controlled: false,
  requires_prescription: false,
  ...over,
});

describe("counter cart", () => {
  it("adds to an existing line of the same product and unit", () => {
    const once = addItem([], item());
    const twice = addItem(once, item({ key: "b" }));
    expect(twice).toHaveLength(1);
    expect(twice[0]?.qty).toBe(2);
    expect(addItem(twice, item({ key: "c", unit: "tablet" }))).toHaveLength(2);
  });

  it("keeps a line with a chosen batch separate", () => {
    const items = addItem(
      [item({ batch_id: 7, batch_reason: "longer expiry" })],
      item({ key: "b" }),
    );
    expect(items).toHaveLength(2);
  });

  it("builds the API cart with safe money values", () => {
    const body = toCart({
      ...EMPTY_CART,
      items: [item({ discount: "abc" }), item({ key: "b", discount: "2.5" })],
      bill_discount: " 10 ",
      customer_name: "  ",
    });
    expect(body.lines.map((l) => l.discount)).toEqual(["0", "2.5"]);
    expect(body.bill_discount).toBe("10");
    expect(body.customer_name).toBeNull();
    expect(body.lines[0]?.batch_reason).toBeNull();
  });
});

describe("cash helpers", () => {
  it("computes change only when enough cash is given", () => {
    expect(changeDue("126.00", "")).toBeNull();
    expect(changeDue("126.00", "100")).toBeNull();
    expect(changeDue("126.00", "500")).toBe("374.00");
    expect(changeDue("13.33", "20")).toBe("6.67");
  });

  it("suggests the exact amount and round notes", () => {
    expect(cashSuggestions("126.00")).toEqual([126, 150, 200, 500]);
    expect(cashSuggestions("0")).toEqual([]);
  });
});
