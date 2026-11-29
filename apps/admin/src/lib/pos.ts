import type { Schemas } from "@pharmnetix/api-client";

export type SearchHit = Schemas["SearchHit"];
export type Quote = Schemas["QuoteOut"];
export type QuoteLine = Schemas["QuoteLine"];
export type SaleOut = Schemas["SaleOut"];
export type SaleSummary = Schemas["SaleSummary"];
export type HoldOut = Schemas["HoldOut"];
export type DaySummary = Schemas["DaySummary"];
export type Prescription = Schemas["Prescription"];
export type PaymentMethod = Schemas["SaleIn"]["payment_method"];

/** One line on the counter. `key` is local so the same product can appear twice (two units). */
export type CartItem = {
  key: string;
  product_id: number;
  name: string;
  base_unit: string;
  units: { unit: string; factor: number; price: string | null }[];
  unit: string;
  qty: number;
  discount: string;
  batch_id?: number | null;
  batch_reason?: string | null;
  prescription?: Prescription | null;
  is_controlled: boolean;
  requires_prescription: boolean;
};

export type CartState = {
  items: CartItem[];
  bill_discount: string;
  customer_name: string;
  hold_id: number | null;
};

export const EMPTY_CART: CartState = {
  items: [],
  bill_discount: "",
  customer_name: "",
  hold_id: null,
};

export const PAYMENT_LABEL: Record<PaymentMethod, string> = {
  cash: "Cash",
  card: "Card",
  wallet: "JazzCash / Easypaisa",
};

let seq = 0;
export function newKey(): string {
  seq += 1;
  return `l${Date.now().toString(36)}${seq}`;
}

/** The unit a cashier most often sells: a strip if there is one, else the price unit. */
export function defaultSellUnit(hit: SearchHit): string {
  const strip = hit.units.find((u) => u.unit === "strip");
  return strip ? strip.unit : hit.price_unit;
}

export function fromHit(hit: SearchHit): CartItem {
  return {
    key: newKey(),
    product_id: hit.product_id,
    name: `${hit.brand_name} ${hit.strength}`,
    base_unit: hit.base_unit,
    units: hit.units.map((u) => ({ unit: u.unit, factor: u.factor, price: u.price ?? null })),
    unit: defaultSellUnit(hit),
    qty: 1,
    discount: "",
    is_controlled: hit.is_controlled,
    requires_prescription: hit.requires_prescription,
  };
}

/** Same product and unit already on the bill (without overrides): add to it instead. */
export function addItem(items: CartItem[], item: CartItem): CartItem[] {
  const same = items.find(
    (i) => i.product_id === item.product_id && i.unit === item.unit && !i.batch_id,
  );
  if (same) return items.map((i) => (i === same ? { ...i, qty: i.qty + item.qty } : i));
  return [...items, item];
}

const money = (v: string) => (/^\d+(\.\d{1,2})?$/.test(v.trim()) ? v.trim() : "0");

/** The API's Cart body. */
export function toCart(state: CartState) {
  return {
    lines: state.items.map((i) => ({
      product_id: i.product_id,
      qty: i.qty,
      unit: i.unit,
      discount: money(i.discount),
      batch_id: i.batch_id ?? null,
      batch_reason: i.batch_id ? (i.batch_reason ?? null) : null,
      prescription: i.prescription ?? null,
    })),
    bill_discount: money(state.bill_discount),
    customer_name: state.customer_name.trim() || null,
  };
}

/** Rebuild counter lines from a held bill and a fresh search of each product. */
type HeldLine = {
  product_id: number;
  qty: number;
  unit?: string | null;
  discount?: string;
  batch_id?: number | null;
  batch_reason?: string | null;
  prescription?: Prescription | null;
};

export function itemsFromHold(
  cart: { lines?: HeldLine[] },
  hits: Map<number, SearchHit>,
): CartItem[] {
  const items: CartItem[] = [];
  for (const line of cart.lines ?? []) {
    const hit = hits.get(line.product_id);
    if (!hit) continue;
    items.push({
      ...fromHit(hit),
      qty: line.qty,
      unit: line.unit ?? hit.price_unit,
      discount: line.discount && Number(line.discount) > 0 ? String(line.discount) : "",
      batch_id: line.batch_id ?? null,
      batch_reason: line.batch_reason ?? null,
      prescription: line.prescription ?? null,
    });
  }
  return items;
}

/** Change to give back, as a decimal string; null if not enough cash yet. */
export function changeDue(total: string, received: string): string | null {
  const r = Number(received);
  const t = Number(total);
  if (!received.trim() || Number.isNaN(r) || r < t) return null;
  return (Math.round((r - t) * 100) / 100).toFixed(2);
}

/** Quick cash buttons: exact, then the next round notes above the total. */
export function cashSuggestions(total: string): number[] {
  const t = Number(total);
  if (!t) return [];
  const out = new Set<number>([Math.ceil(t)]);
  for (const note of [50, 100, 500, 1000, 5000]) {
    const v = Math.ceil(t / note) * note;
    if (v > t) out.add(v);
    if (out.size >= 4) break;
  }
  return [...out].sort((a, b) => a - b).slice(0, 4);
}

export const posKeys = {
  search: (q: string) => ["pos", "search", q] as const,
  quote: (body: unknown) => ["pos", "quote", body] as const,
  holds: ["pos", "holds"] as const,
  sales: ["pos", "sales"] as const,
  sale: (id: number) => ["pos", "sale", id] as const,
  day: ["pos", "day"] as const,
};
