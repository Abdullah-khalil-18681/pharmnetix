import { Badge, GlassCard, listContainer, listItem } from "@pharmnetix/ui";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Ban,
  Boxes,
  CalendarClock,
  PackageX,
  TrendingDown,
  CircleCheck,
  CircleX,
  Database,
  FileScan,
  Package,
  ScanBarcode,
  Server,
  Sparkles,
} from "lucide-react";
import { motion } from "motion/react";
import { Link } from "react-router";
import { useMe } from "@/auth/context";
import { api } from "@/lib/api";
import { alertsQuery } from "@/lib/inventory";
import { greeting } from "@/lib/format";
import { visibleNav } from "@/lib/nav";

const ROADMAP = [
  { icon: Package, title: "Catalogue & suppliers", when: "Live" },
  { icon: Boxes, title: "Batches, expiry & stock ledger", when: "Live" },
  { icon: FileScan, title: "AI invoice scanning", when: "Next" },
  { icon: ScanBarcode, title: "Point of sale", when: "Planned" },
];

const today = new Intl.DateTimeFormat("en-PK", {
  weekday: "long",
  day: "numeric",
  month: "long",
  timeZone: "Asia/Karachi",
});

export function DashboardPage() {
  const me = useMe();
  const shortcuts = visibleNav(me.permissions).filter((i) => i.to !== "/");
  const firstName = me.full_name.split(" ")[0] ?? me.full_name;

  return (
    <div>
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="mb-8">
        <p className="text-sm font-medium text-brand-700">{today.format(new Date())}</p>
        <h1 className="mt-1 text-[28px] font-semibold tracking-tight text-slate-900">
          {greeting()}, {firstName}
        </h1>
        <p className="mt-1 text-sm text-slate-500">
          Signed in as {me.role.name.toLowerCase()}. Here is what you can do today.
        </p>
      </motion.div>

      <motion.div
        variants={listContainer}
        initial="hidden"
        animate="show"
        className="grid gap-4 lg:grid-cols-3"
      >
        <div className="grid gap-4 sm:grid-cols-2 lg:col-span-2">
          {shortcuts.length === 0 && (
            <motion.div variants={listItem} className="sm:col-span-2">
              <GlassCard className="p-6 text-sm text-slate-500">
                Your role has no admin pages yet. Counter and stock screens arrive in the next
                modules.
              </GlassCard>
            </motion.div>
          )}
          {shortcuts.map((item) => (
            <motion.div key={item.to} variants={listItem} whileHover={{ y: -3 }}>
              <Link to={item.to} className="group block h-full">
                <GlassCard className="h-full p-5 transition-shadow duration-300 group-hover:shadow-[var(--shadow-glass-lg)]">
                  <div className="flex items-start justify-between">
                    <div className="grid size-10 place-items-center rounded-xl bg-brand-50/90 text-brand-700 ring-1 ring-brand-100">
                      <item.icon className="size-5" strokeWidth={1.8} />
                    </div>
                    <ArrowUpRight className="size-4 text-slate-400 transition-all duration-300 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-brand-600" />
                  </div>
                  <p className="mt-4 font-medium text-slate-900">{item.label}</p>
                  <p className="mt-0.5 text-sm text-slate-500">{item.description}</p>
                </GlassCard>
              </Link>
            </motion.div>
          ))}
        </div>

        <div className="space-y-4">
          <motion.div variants={listItem}>
            <StockAlerts />
          </motion.div>
          <motion.div variants={listItem}>
            <SystemStatus />
          </motion.div>
          <motion.div variants={listItem}>
            <GlassCard className="p-5">
              <div className="mb-3 flex items-center gap-2 text-sm font-medium text-slate-900">
                <Sparkles className="size-4 text-brand-600" strokeWidth={1.8} />
                Coming to PharmNetix
              </div>
              <ul className="space-y-2.5">
                {ROADMAP.map((r) => (
                  <li key={r.title} className="flex items-center gap-3 text-sm text-slate-600">
                    <r.icon className="size-4 text-slate-400" strokeWidth={1.8} />
                    <span className="flex-1">{r.title}</span>
                    <span className="text-xs text-slate-400">{r.when}</span>
                  </li>
                ))}
              </ul>
            </GlassCard>
          </motion.div>
        </div>
      </motion.div>
    </div>
  );
}

function SystemStatus() {
  const { data, isLoading } = useQuery({
    queryKey: ["ready"],
    queryFn: async () => {
      const res = await api.GET("/api/v1/ready");
      return res.data ?? res.error ?? null;
    },
    refetchInterval: 60_000,
  });

  const rows = [
    { name: "API server", icon: Server, up: !!data },
    { name: "Database", icon: Database, up: data?.checks?.database === "up" },
  ];

  return (
    <GlassCard className="p-5">
      <p className="mb-3 text-sm font-medium text-slate-900">System status</p>
      <ul className="space-y-2.5">
        {rows.map((r) => (
          <li key={r.name} className="flex items-center gap-3 text-sm text-slate-600">
            <r.icon className="size-4 text-slate-400" strokeWidth={1.8} />
            <span className="flex-1">{r.name}</span>
            {isLoading ? (
              <Badge>Checking</Badge>
            ) : r.up ? (
              <Badge tone="success" icon={CircleCheck}>
                Running
              </Badge>
            ) : (
              <Badge tone="danger" icon={CircleX}>
                Down
              </Badge>
            )}
          </li>
        ))}
      </ul>
    </GlassCard>
  );
}

function StockAlerts() {
  const { data } = useQuery(alertsQuery);
  const rows = [
    {
      label: "Expired batches",
      icon: PackageX,
      value: data?.expired_batches,
      status: "expired",
      tone: "danger" as const,
    },
    {
      label: "Expiring soon",
      icon: CalendarClock,
      value: data ? data.expiring.urgent + data.expiring.soon : undefined,
      status: "expiring",
      tone: "warning" as const,
    },
    {
      label: "Low stock",
      icon: TrendingDown,
      value: data?.low_stock,
      status: "low",
      tone: "warning" as const,
    },
    {
      label: "Out of stock",
      icon: Ban,
      value: data?.out_of_stock,
      status: "out",
      tone: "neutral" as const,
    },
  ];
  return (
    <GlassCard className="p-5">
      <p className="mb-3 text-sm font-medium text-slate-900">Stock alerts</p>
      <ul className="space-y-1">
        {rows.map((r) => (
          <li key={r.status}>
            <Link
              to={`/inventory?status=${r.status}`}
              className="flex items-center gap-3 rounded-lg px-1.5 py-1.5 text-sm text-slate-600 transition-colors hover:bg-white/60"
            >
              <r.icon className="size-4 text-slate-400" strokeWidth={1.8} />
              <span className="flex-1">{r.label}</span>
              {r.value === undefined ? (
                <Badge>…</Badge>
              ) : r.value === 0 ? (
                <Badge tone="success">None</Badge>
              ) : (
                <Badge tone={r.tone}>{r.value}</Badge>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </GlassCard>
  );
}
