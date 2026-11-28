import { unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  cn,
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
} from "@pharmnetix/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Ban,
  Boxes,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  PackageX,
  Search,
  TrendingDown,
  type LucideIcon,
} from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { api, type StockRow } from "@/lib/api";
import { capitalise, categoriesQuery } from "@/lib/catalogue";
import { alertsQuery, expiryBadge, formatExpiry } from "@/lib/inventory";
import { formatQty } from "@/lib/units";
import { useDebounced } from "@/lib/useDebounced";
import { StockSheet } from "./StockSheet";

const PAGE_SIZE = 25;
const STATUSES = ["all", "in_stock", "low", "out", "expiring", "expired"] as const;
type Status = (typeof STATUSES)[number];
const STATUS_LABEL: Record<Status, string> = {
  all: "All products",
  in_stock: "In stock",
  low: "Low stock",
  out: "Out of stock",
  expiring: "Expiring soon",
  expired: "Has expired stock",
};

export function StockPage() {
  const [params, setParams] = useSearchParams();
  const initial = params.get("status");
  const [status, setStatusState] = useState<Status>(
    STATUSES.includes(initial as Status) ? (initial as Status) : "all",
  );
  const [search, setSearch] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<StockRow | null>(null);
  const q = useDebounced(search.trim());

  const setStatus = (s: Status) => {
    setStatusState(s);
    setOffset(0);
    setParams(s === "all" ? {} : { status: s }, { replace: true });
  };

  const { data: categories } = useQuery(categoriesQuery);
  const { data: alerts } = useQuery(alertsQuery);
  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["stock", { q, categoryId, status, offset }],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inventory/stock", {
          params: {
            query: {
              q: q || undefined,
              category_id: categoryId ? Number(categoryId) : undefined,
              status,
              limit: PAGE_SIZE,
              offset,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const items = data?.items ?? [];
  const total = data?.total ?? 0;

  return (
    <>
      <PageHeader
        icon={Boxes}
        title="Stock"
        description="What is on the shelf, batch by batch. Expired stock is never counted as sellable."
      />

      <motion.div
        variants={listContainer}
        initial="hidden"
        animate="show"
        className="mb-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
      >
        <AlertTile
          icon={PackageX}
          label="Expired batches"
          value={alerts?.expired_batches}
          hint="Write off or return"
          tone="danger"
          active={status === "expired"}
          onClick={() => setStatus(status === "expired" ? "all" : "expired")}
        />
        <AlertTile
          icon={CalendarClock}
          label="Expiring soon"
          value={alerts ? alerts.expiring.urgent + alerts.expiring.soon : undefined}
          hint={alerts ? `within ${alerts.thresholds.soon} days` : ""}
          tone="warning"
          active={status === "expiring"}
          onClick={() => setStatus(status === "expiring" ? "all" : "expiring")}
        />
        <AlertTile
          icon={TrendingDown}
          label="Low stock"
          value={alerts?.low_stock}
          hint="below reorder level"
          tone="warning"
          active={status === "low"}
          onClick={() => setStatus(status === "low" ? "all" : "low")}
        />
        <AlertTile
          icon={Ban}
          label="Out of stock"
          value={alerts?.out_of_stock}
          hint="active products"
          tone="neutral"
          active={status === "out"}
          onClick={() => setStatus(status === "out" ? "all" : "out")}
        />
      </motion.div>

      <div className="glass mb-4 grid gap-3 rounded-glass p-4 md:grid-cols-[2fr_1fr_1fr]">
        <Input
          icon={Search}
          placeholder="Search brand or generic name"
          aria-label="Search stock"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
          }}
        />
        <Select
          aria-label="Category"
          value={categoryId}
          onChange={(e) => {
            setCategoryId(e.target.value);
            setOffset(0);
          }}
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
          onChange={(e) => setStatus(e.target.value as Status)}
        >
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </Select>
      </div>

      <Table>
        <THead>
          <tr>
            <TH>Product</TH>
            <TH>Sellable stock</TH>
            <TH>Nearest expiry</TH>
            <TH>Status</TH>
          </tr>
        </THead>
        {isLoading ? (
          <tbody>
            {Array.from({ length: 6 }, (_, i) => (
              <tr key={i} className={rowClass}>
                <TD colSpan={4}>
                  <Skeleton className="h-9 w-full" />
                </TD>
              </tr>
            ))}
          </tbody>
        ) : (
          <motion.tbody
            key={`${q}-${categoryId}-${status}-${offset}`}
            variants={listContainer}
            initial="hidden"
            animate="show"
            className={isFetching ? "opacity-60 transition-opacity" : "transition-opacity"}
          >
            {items.map((row) => {
              const p = row.product;
              const badge = expiryBadge(row.expiry_status, row.days_to_expiry);
              return (
                <motion.tr
                  key={p.id}
                  variants={listItem}
                  className={`${rowClass} cursor-pointer`}
                  onClick={() => setSelected(row)}
                >
                  <TD>
                    <p className="font-medium text-slate-900">
                      {p.brand_name}{" "}
                      <span className="font-normal text-slate-500">{p.strength}</span>
                    </p>
                    <p className="text-[13px] text-slate-500">
                      {p.generic_name} · {capitalise(p.dosage_form)}
                      {p.category && ` · ${p.category}`}
                    </p>
                  </TD>
                  <TD>
                    <p className="font-medium tabular-nums text-slate-900">
                      {formatQty(row.on_hand, p.base_unit, p.units)}
                    </p>
                    <p className="text-[12px] text-slate-400">
                      {row.batches} {row.batches === 1 ? "batch" : "batches"}
                      {p.reorder_level > 0 && ` · reorder at ${p.reorder_level}`}
                    </p>
                  </TD>
                  <TD>
                    <p className="tabular-nums text-slate-700">
                      {formatExpiry(row.nearest_expiry)}
                    </p>
                    {badge && (
                      <Badge tone={badge.tone} icon={CalendarClock} className="mt-0.5">
                        {badge.label}
                      </Badge>
                    )}
                  </TD>
                  <TD>
                    <div className="flex flex-wrap gap-1">
                      {row.out_of_stock && p.is_active && <Badge icon={Ban}>Out of stock</Badge>}
                      {row.low_stock && (
                        <Badge tone="warning" icon={TrendingDown}>
                          Low
                        </Badge>
                      )}
                      {row.expired_qty > 0 && (
                        <Badge tone="danger" icon={PackageX}>
                          {formatQty(row.expired_qty, p.base_unit)} expired
                        </Badge>
                      )}
                      {!p.is_active && <Badge>Inactive</Badge>}
                    </div>
                  </TD>
                </motion.tr>
              );
            })}
          </motion.tbody>
        )}
      </Table>

      {!isLoading && items.length === 0 && (
        <EmptyState
          icon={Boxes}
          title={status === "all" && !q ? "No stock yet" : "Nothing matches"}
        >
          {status === "all" && !q
            ? "Open a product and add its opening stock, or confirm a supplier invoice."
            : "Try another filter."}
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

      <StockSheet row={selected} onClose={() => setSelected(null)} />
    </>
  );
}

const TONES = {
  danger: "text-rose-600 bg-rose-50/90 ring-rose-100",
  warning: "text-amber-600 bg-amber-50/90 ring-amber-100",
  neutral: "text-slate-500 bg-slate-50/90 ring-slate-200/70",
};

function AlertTile({
  icon: Icon,
  label,
  value,
  hint,
  tone,
  active,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  value: number | undefined;
  hint: string;
  tone: keyof typeof TONES;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <motion.button
      variants={listItem}
      whileHover={{ y: -2 }}
      whileTap={{ scale: 0.98 }}
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "glass flex items-center gap-3.5 rounded-glass p-4 text-left transition-shadow",
        active && "ring-2 ring-brand-400/70",
      )}
    >
      <div
        className={cn("grid size-10 shrink-0 place-items-center rounded-xl ring-1", TONES[tone])}
      >
        <Icon className="size-5" strokeWidth={1.8} />
      </div>
      <div className="min-w-0">
        <p className="text-[22px] font-semibold leading-none tabular-nums text-slate-900">
          {value ?? "–"}
        </p>
        <p className="mt-1 truncate text-[13px] font-medium text-slate-700">{label}</p>
        <p className="truncate text-[12px] text-slate-400">{hint}</p>
      </div>
    </motion.button>
  );
}
