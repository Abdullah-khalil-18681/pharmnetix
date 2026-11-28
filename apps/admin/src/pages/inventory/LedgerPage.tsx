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
} from "@pharmnetix/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { BookOpenText, ChevronLeft, ChevronRight, FilterX, Lock } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { MOVEMENTS, type MovementType } from "@/lib/inventory";

const PAGE_SIZE = 30;
const dayStart = (d: string) => (d ? `${d}T00:00:00+05:00` : undefined);
const nextDay = (d: string) => {
  if (!d) return undefined;
  const n = new Date(`${d}T00:00:00+05:00`);
  n.setUTCDate(n.getUTCDate() + 1);
  return n.toISOString();
};

export function LedgerPage() {
  const [type, setType] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [offset, setOffset] = useState(0);

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["movements", { type, from, to, offset }],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inventory/movements", {
          params: {
            query: {
              type: (type || undefined) as MovementType | undefined,
              date_from: dayStart(from),
              date_to: nextDay(to),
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
  const reset = (fn: () => void) => {
    fn();
    setOffset(0);
  };

  return (
    <>
      <PageHeader
        icon={BookOpenText}
        title="Stock ledger"
        description="Every change to stock, newest first. Entries can never be edited or deleted; mistakes are fixed with a new entry."
      />
      <div className="glass mb-4 grid gap-3 rounded-glass p-4 sm:grid-cols-2 lg:grid-cols-[1.5fr_1fr_1fr_auto]">
        <Select
          aria-label="Movement type"
          value={type}
          onChange={(e) => reset(() => setType(e.target.value))}
        >
          <option value="">All movements</option>
          {Object.entries(MOVEMENTS).map(([code, m]) => (
            <option key={code} value={code}>
              {m.label}
            </option>
          ))}
        </Select>
        <Input
          aria-label="From date"
          type="date"
          value={from}
          onChange={(e) => reset(() => setFrom(e.target.value))}
        />
        <Input
          aria-label="To date"
          type="date"
          value={to}
          onChange={(e) => reset(() => setTo(e.target.value))}
        />
        <Button
          variant="ghost"
          icon={FilterX}
          disabled={!type && !from && !to}
          onClick={() => reset(() => (setType(""), setFrom(""), setTo("")))}
        >
          Clear
        </Button>
      </div>

      <Table>
        <THead>
          <tr>
            <TH>When</TH>
            <TH>Product</TH>
            <TH>Movement</TH>
            <TH className="text-right">Change</TH>
            <TH className="text-right">Balance</TH>
            <TH>Reason / by</TH>
          </tr>
        </THead>
        {isLoading ? (
          <tbody>
            {Array.from({ length: 6 }, (_, i) => (
              <tr key={i} className={rowClass}>
                <TD colSpan={6}>
                  <Skeleton className="h-7 w-full" />
                </TD>
              </tr>
            ))}
          </tbody>
        ) : (
          <motion.tbody
            key={`${type}-${from}-${to}-${offset}`}
            variants={listContainer}
            initial="hidden"
            animate="show"
            className={isFetching ? "opacity-60 transition-opacity" : "transition-opacity"}
          >
            {items.map((m) => {
              const meta = MOVEMENTS[m.type];
              return (
                <motion.tr key={m.id} variants={listItem} className={rowClass}>
                  <TD className="whitespace-nowrap text-[13px] text-slate-600">
                    {formatDateTime(m.at)}
                  </TD>
                  <TD>
                    <p className="font-medium text-slate-900">{m.product_name}</p>
                    <p className="font-mono text-[12px] text-slate-500">{m.batch_no}</p>
                  </TD>
                  <TD>
                    {meta ? (
                      <Badge tone={meta.tone} icon={meta.icon}>
                        {meta.label}
                      </Badge>
                    ) : (
                      m.type
                    )}
                  </TD>
                  <TD
                    className={`text-right font-semibold tabular-nums ${m.qty_delta > 0 ? "text-emerald-700" : "text-rose-700"}`}
                  >
                    {m.qty_delta > 0 ? "+" : "−"}
                    {Math.abs(m.qty_delta)}
                    <span className="ml-1 text-[12px] font-normal text-slate-400">
                      {m.base_unit}
                    </span>
                  </TD>
                  <TD className="text-right tabular-nums text-slate-600">{m.qty_after}</TD>
                  <TD className="text-[13px]">
                    {m.reason && <p className="text-slate-700">{m.reason}</p>}
                    <p className="text-slate-400">{m.user ?? "System"}</p>
                  </TD>
                </motion.tr>
              );
            })}
          </motion.tbody>
        )}
      </Table>

      {!isLoading && items.length === 0 && (
        <EmptyState icon={Lock} title="No movements for these filters" />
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
              Newer
            </Button>
            <Button
              variant="secondary"
              size="sm"
              disabled={offset + PAGE_SIZE >= total}
              onClick={() => setOffset(offset + PAGE_SIZE)}
            >
              Older
              <ChevronRight className="size-4" />
            </Button>
          </div>
        </div>
      )}
    </>
  );
}
