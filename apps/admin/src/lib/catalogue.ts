import { unwrap } from "@pharmnetix/api-client";
import { api } from "./api";

export const categoriesQuery = {
  queryKey: ["categories"],
  queryFn: () => unwrap(api.GET("/api/v1/categories")),
  staleTime: 5 * 60_000,
};

export const catalogueMetaQuery = {
  queryKey: ["catalogue-meta"],
  queryFn: () => unwrap(api.GET("/api/v1/products/meta")),
  staleTime: Infinity,
};

export const capitalise = (s: string) => (s ? s[0]?.toUpperCase() + s.slice(1) : s);

/** Columns of the CSV import template, in order (matches the backend importer). */
export const IMPORT_COLUMNS = [
  "brand_name",
  "generic_name",
  "strength",
  "dosage_form",
  "pack_size",
  "base_unit",
  "manufacturer",
  "category",
  "mrp",
  "retail_price",
  "reorder_level",
  "is_controlled",
  "requires_prescription",
  "barcode",
] as const;

export function templateCsv(): string {
  const example = [
    "Panadol",
    "Paracetamol",
    "500 mg",
    "tablet",
    "10x10",
    "tablet",
    "GSK",
    "Analgesics",
    "150",
    "140",
    "50",
    "no",
    "no",
    "8964000123456",
  ];
  return `${IMPORT_COLUMNS.join(",")}\n${example.join(",")}\n`;
}
