export type UnitDef = { name: string; factor: number };

/**
 * Show a base-unit quantity the way staff count shelves:
 * 235 tablets with box=100 and strip=10  ->  "2 box · 3 strip · 5 tablet".
 */
export function formatQty(qty: number, baseUnit: string, units: UnitDef[] = []): string {
  if (qty === 0) return `0 ${baseUnit}`;
  const sign = qty < 0 ? "−" : "";
  let rest = Math.abs(qty);
  const parts: string[] = [];
  for (const u of [...units].sort((a, b) => b.factor - a.factor)) {
    const n = Math.floor(rest / u.factor);
    if (n > 0) {
      parts.push(`${n} ${u.name}`);
      rest -= n * u.factor;
    }
  }
  if (rest > 0 || parts.length === 0) parts.push(`${rest} ${baseUnit}`);
  return sign + parts.join(" · ");
}

/** Convert a quantity entered in some unit to base units (mirrors the backend rule). */
export function toBase(qty: number, unit: string, baseUnit: string, units: UnitDef[]): number {
  if (unit === baseUnit) return qty;
  const u = units.find((x) => x.name === unit);
  return u ? qty * u.factor : qty;
}
