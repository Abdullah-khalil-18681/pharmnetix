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
import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleDot,
  FilterX,
  ScrollText,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Fragment, useState } from "react";
import { api, type AuditOut } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { AUDIT_ACTIONS } from "@/lib/labels";

const PAGE_SIZE = 25;

type Filters = { action: string; from: string; to: string };
const EMPTY: Filters = { action: "", from: "", to: "" };

/** Turn a yyyy-mm-dd input into an ISO instant at the start of that day in Pakistan time. */
const dayStart = (d: string) => (d ? `${d}T00:00:00+05:00` : undefined);
const nextDayStart = (d: string) => {
  if (!d) return undefined;
  const next = new Date(`${d}T00:00:00+05:00`);
  next.setUTCDate(next.getUTCDate() + 1);
  return next.toISOString();
};

export function AuditPage() {
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<number | null>(null);

  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["audit", filters, offset],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/audit", {
          params: {
            query: {
              action: filters.action || undefined,
              date_from: dayStart(filters.from),
              date_to: nextDayStart(filters.to),
              limit: PAGE_SIZE,
              offset,
            },
          },
        }),
      ),
    placeholderData: keepPreviousData,
  });

  const update = (patch: Partial<Filters>) => {
    setFilters((f) => ({ ...f, ...patch }));
    setOffset(0);
  };

  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const hasFilters = JSON.stringify(filters) !== JSON.stringify(EMPTY);

  return (
    <>
      <PageHeader
        icon={ScrollText}
        title="Audit log"
        description="A permanent record of sign-ins, account changes and permission changes. Entries cannot be edited or deleted."
      />

      <div className="glass mb-4 grid gap-3 rounded-glass p-4 sm:grid-cols-2 lg:grid-cols-[1.6fr_1fr_1fr_auto]">
        <Select
          aria-label="Action"
          value={filters.action}
          onChange={(e) => update({ action: e.target.value })}
        >
          <option value="">All actions</option>
          {Object.entries(AUDIT_ACTIONS).map(([code, a]) => (
            <option key={code} value={code}>
              {a.label}
            </option>
          ))}
        </Select>
        <Input
          aria-label="From date"
          type="date"
          value={filters.from}
          onChange={(e) => update({ from: e.target.value })}
        />
        <Input
          aria-label="To date"
          type="date"
          value={filters.to}
          onChange={(e) => update({ to: e.target.value })}
        />
        <Button variant="ghost" icon={FilterX} disabled={!hasFilters} onClick={() => update(EMPTY)}>
          Clear
        </Button>
      </div>

      <Table>
        <THead>
          <tr>
            <TH className="w-8" />
            <TH>When</TH>
            <TH>Who</TH>
            <TH>What</TH>
            <TH>Target</TH>
            <TH>IP address</TH>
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
            key={`${offset}-${filters.action}-${filters.from}-${filters.to}`}
            variants={listContainer}
            initial="hidden"
            animate="show"
            className={isFetching ? "opacity-60 transition-opacity" : "transition-opacity"}
          >
            {items.map((e) => (
              <Fragment key={e.id}>
                <motion.tr
                  variants={listItem}
                  className={`${rowClass} cursor-pointer`}
                  onClick={() => setOpen(open === e.id ? null : e.id)}
                  aria-expanded={open === e.id}
                >
                  <TD className="pr-0">
                    <ChevronDown
                      className={`size-4 text-slate-400 transition-transform duration-200 ${open === e.id ? "rotate-180" : ""}`}
                    />
                  </TD>
                  <TD className="whitespace-nowrap text-slate-600">{formatDateTime(e.at)}</TD>
                  <TD className="whitespace-nowrap">
                    {e.actor_username ? (
                      <span className="font-medium text-slate-800">@{e.actor_username}</span>
                    ) : (
                      <span className="text-slate-400">System / unknown</span>
                    )}
                  </TD>
                  <TD>
                    <ActionBadge action={e.action} />
                  </TD>
                  <TD className="text-slate-600">
                    {e.entity}
                    {e.entity_id && <span className="text-slate-400"> · {e.entity_id}</span>}
                  </TD>
                  <TD className="font-mono text-[12.5px] text-slate-500">{e.ip ?? "—"}</TD>
                </motion.tr>
                <AnimatePresence initial={false}>
                  {open === e.id && (
                    <tr>
                      <td colSpan={6} className="p-0">
                        <motion.div
                          initial={{ height: 0, opacity: 0 }}
                          animate={{ height: "auto", opacity: 1 }}
                          exit={{ height: 0, opacity: 0 }}
                          transition={{ duration: 0.22 }}
                          className="overflow-hidden"
                        >
                          <EntryDetail entry={e} />
                        </motion.div>
                      </td>
                    </tr>
                  )}
                </AnimatePresence>
              </Fragment>
            ))}
          </motion.tbody>
        )}
      </Table>

      {!isLoading && items.length === 0 && (
        <EmptyState icon={ScrollText} title="No entries match these filters" />
      )}

      {total > 0 && (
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

function ActionBadge({ action }: { action: string }) {
  const meta = AUDIT_ACTIONS[action];
  if (!meta) return <Badge icon={CircleDot}>{action}</Badge>;
  return (
    <Badge tone={meta.tone} icon={meta.icon}>
      {meta.label}
    </Badge>
  );
}

function EntryDetail({ entry }: { entry: AuditOut }) {
  const keys = [
    ...new Set([...Object.keys(entry.before ?? {}), ...Object.keys(entry.after ?? {})]),
  ];
  return (
    <div className="border-b border-slate-900/[0.05] bg-white/35 px-12 py-4">
      {keys.length === 0 ? (
        <p className="text-[13px] text-slate-500">No field changes recorded for this event.</p>
      ) : (
        <table className="text-[13px]">
          <thead>
            <tr className="text-left text-[11.5px] uppercase tracking-wide text-slate-400">
              <th className="pb-1.5 pr-8 font-medium">Field</th>
              <th className="pb-1.5 pr-8 font-medium">Before</th>
              <th className="pb-1.5 font-medium">After</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((k) => {
              const before = show(entry.before?.[k]);
              const after = show(entry.after?.[k]);
              const changed = entry.before && before !== after;
              return (
                <tr key={k}>
                  <td className="py-0.5 pr-8 font-medium text-slate-600">{k}</td>
                  <td className="py-0.5 pr-8 text-slate-500">{entry.before ? before : "—"}</td>
                  <td
                    className={`py-0.5 ${changed ? "font-medium text-brand-700" : "text-slate-700"}`}
                  >
                    {after}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <p className="mt-3 font-mono text-[11px] text-slate-400">request {entry.request_id ?? "—"}</p>
    </div>
  );
}

function show(value: unknown): string {
  if (value === undefined || value === null) return "—";
  if (Array.isArray(value)) return value.join(", ");
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}
