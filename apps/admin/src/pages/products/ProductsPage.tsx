import { unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  EmptyState,
  Input,
  listContainer,
  listItem,
  PageHeader,
  rowClass,
  Select,
  Skeleton,
  Table,
  TD,
  TH,
  THead,
  Tooltip,
} from "@pharmnetix/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  BadgeCheck,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  FileText,
  Package,
  Plus,
  Search,
  ShieldAlert,
  TriangleAlert,
  Upload,
} from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { useSession } from "@/auth/context";
import { api, type ProductOut } from "@/lib/api";
import { capitalise, categoriesQuery } from "@/lib/catalogue";
import { formatPKR } from "@/lib/format";
import { useDebounced } from "@/lib/useDebounced";
import { ImportDialog } from "./ImportDialog";
import { ProductSheet } from "./ProductSheet";

const PAGE_SIZE = 20;
type Status = "all" | "active" | "inactive";

export function ProductsPage() {
  const { can } = useSession();
  const canEdit = can("catalogue.edit");
  const [search, setSearch] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [status, setStatus] = useState<Status>("all");
  const [controlled, setControlled] = useState("");
  const [offset, setOffset] = useState(0);
  const [sheet, setSheet] = useState<{ open: boolean; product: ProductOut | null }>({
    open: false,
    product: null,
  });
  const [importOpen, setImportOpen] = useState(false);
  const q = useDebounced(search.trim());

  const { data: categories } = useQuery(categoriesQuery);
  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["products", { q, categoryId, status, controlled, offset }],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products", {
          params: {
            query: {
              q: q || undefined,
              category_id: categoryId ? Number(categoryId) : undefined,
              status,
              controlled: controlled === "" ? undefined : controlled === "yes",
              limit: PAGE_SIZE,
              offset,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });

  const resetPage =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setOffset(0);
    };
  const items = data?.items ?? [];
  const total = data?.total ?? 0;

  return (
    <>
      <PageHeader
        icon={Package}
        title="Products"
        description="The single catalogue behind the counter, the store, invoices and forecasts."
        actions={
          canEdit && (
            <>
              <Button variant="secondary" icon={Upload} onClick={() => setImportOpen(true)}>
                Import CSV
              </Button>
              <Button icon={Plus} onClick={() => setSheet({ open: true, product: null })}>
                New product
              </Button>
            </>
          )
        }
      />

      <div className="glass mb-4 grid gap-3 rounded-glass p-4 md:grid-cols-[2fr_1fr_1fr_1fr]">
        <Input
          icon={Search}
          placeholder="Search brand, generic or scan a barcode"
          aria-label="Search products"
          value={search}
          onChange={(e) => resetPage(setSearch)(e.target.value)}
          autoFocus
        />
        <Select
          aria-label="Category"
          value={categoryId}
          onChange={(e) => resetPage(setCategoryId)(e.target.value)}
        >
          <option value="">All categories</option>
          {categories?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Status"
          value={status}
          onChange={(e) => resetPage(setStatus)(e.target.value as Status)}
        >
          <option value="all">Active and inactive</option>
          <option value="active">Active only</option>
          <option value="inactive">Inactive only</option>
        </Select>
        <Select
          aria-label="Controlled"
          value={controlled}
          onChange={(e) => resetPage(setControlled)(e.target.value)}
        >
          <option value="">Any schedule</option>
          <option value="yes">Controlled only</option>
          <option value="no">Not controlled</option>
        </Select>
      </div>

      <Table>
        <THead>
          <tr>
            <TH>Product</TH>
            <TH>Pack</TH>
            <TH className="text-right">Price</TH>
            <TH>Flags</TH>
            <TH>Status</TH>
          </tr>
        </THead>
        {isLoading ? (
          <tbody>
            {Array.from({ length: 6 }, (_, i) => (
              <tr key={i} className={rowClass}>
                <TD colSpan={5}>
                  <Skeleton className="h-9 w-full" />
                </TD>
              </tr>
            ))}
          </tbody>
        ) : (
          <motion.tbody
            key={`${q}-${categoryId}-${status}-${controlled}-${offset}`}
            variants={listContainer}
            initial="hidden"
            animate="show"
            className={isFetching ? "opacity-60 transition-opacity" : "transition-opacity"}
          >
            {items.map((p) => (
              <motion.tr
                key={p.id}
                variants={listItem}
                className={`${rowClass} cursor-pointer`}
                onClick={() => setSheet({ open: true, product: p })}
              >
                <TD>
                  <p className="font-medium text-slate-900">{p.brand_name}</p>
                  <p className="text-[13px] text-slate-500">
                    {p.generic_name} · {p.strength} · {capitalise(p.dosage_form)}
                  </p>
                </TD>
                <TD className="text-slate-600">
                  {p.pack_size}
                  {p.category && <p className="text-[12px] text-slate-400">{p.category.name}</p>}
                </TD>
                <TD className="text-right tabular-nums">
                  <p className="font-medium text-slate-900">{formatPKR(p.retail_price)}</p>
                  <p className="text-[12px] text-slate-400">
                    MRP {formatPKR(p.mrp)} · per {p.price_unit}
                  </p>
                </TD>
                <TD>
                  <div className="flex flex-wrap gap-1">
                    {p.is_controlled ? (
                      <Badge tone="danger" icon={ShieldAlert}>
                        Controlled
                      </Badge>
                    ) : (
                      p.requires_prescription && (
                        <Badge tone="info" icon={FileText}>
                          Rx
                        </Badge>
                      )
                    )}
                    {p.above_mrp && (
                      <Badge tone="warning" icon={TriangleAlert}>
                        Above MRP
                      </Badge>
                    )}
                    <InfoBadge status={p.info_status} />
                  </div>
                </TD>
                <TD>
                  {p.is_active ? (
                    <Badge tone="success">Active</Badge>
                  ) : (
                    <Tooltip content={p.retail_price ? "Hidden from sale" : "Needs a retail price"}>
                      <span>
                        <Badge>Inactive</Badge>
                      </span>
                    </Tooltip>
                  )}
                </TD>
              </motion.tr>
            ))}
          </motion.tbody>
        )}
      </Table>

      {!isLoading && items.length === 0 && (
        <EmptyState icon={q ? Search : Package} title={q ? "No products match" : "No products yet"}>
          {q
            ? "Check the spelling, try the generic name, or scan the barcode."
            : canEdit && "Add your first product, or import your list from a CSV file."}
        </EmptyState>
      )}

      {total > PAGE_SIZE && (
        <div className="mt-4 flex items-center justify-between text-sm text-slate-500">
          <span>
            {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total.toLocaleString()}
          </span>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              icon={ChevronLeft}
              disabled={offset === 0}
              onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
            >
              Previous
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Next
              <ChevronRight className="size-4" />
            </Button>
          </div>
        </div>
      )}

      <ProductSheet
        open={sheet.open}
        product={sheet.product}
        onClose={() => setSheet((s) => ({ ...s, open: false }))}
      />
      <ImportDialog open={importOpen} onClose={() => setImportOpen(false)} />
    </>
  );
}

function InfoBadge({ status }: { status: ProductOut["info_status"] }) {
  if (status === "verified")
    return (
      <Tooltip content="Medicine information verified by a pharmacist">
        <span>
          <Badge tone="success" icon={BadgeCheck}>
            Info
          </Badge>
        </span>
      </Tooltip>
    );
  if (status === "unverified")
    return (
      <Tooltip content="Information written but not yet verified; not shown to customers">
        <span>
          <Badge tone="warning" icon={CircleAlert}>
            Info
          </Badge>
        </span>
      </Tooltip>
    );
  return null;
}
