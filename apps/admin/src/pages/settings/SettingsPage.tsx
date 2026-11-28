import { ApiError, unwrap } from "@pharmnetix/api-client";
import { Badge, GlassCard, Input, PageHeader, Skeleton, Switch, toast } from "@pharmnetix/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Settings } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { api, type SettingOut } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

export function SettingsPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["settings"],
    queryFn: () => unwrap(api.GET("/api/v1/settings")),
  });

  const groups = new Map<string, SettingOut[]>();
  for (const s of data ?? []) groups.set(s.group, [...(groups.get(s.group) ?? []), s]);

  return (
    <>
      <PageHeader
        icon={Settings}
        title="Settings"
        description="Pharmacy rules you can change without a software update. Every change is audited."
      />
      {isLoading ? (
        <GlassCard className="space-y-3 p-6">
          <Skeleton className="h-6 w-48" />
          <Skeleton className="h-16 w-full" />
        </GlassCard>
      ) : (
        <div className="space-y-5">
          {[...groups.entries()].map(([group, settings]) => (
            <motion.div key={group} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
              <GlassCard className="divide-y divide-slate-900/[0.06]">
                <h2 className="px-6 py-4 text-[12px] font-semibold uppercase tracking-wide text-brand-700">
                  {group}
                </h2>
                {settings.map((s) => (
                  <SettingRow key={s.key} setting={s} />
                ))}
              </GlassCard>
            </motion.div>
          ))}
        </div>
      )}
    </>
  );
}

function SettingRow({ setting }: { setting: SettingOut }) {
  const qc = useQueryClient();
  const [draft, setDraft] = useState(String(setting.value));
  const save = useMutation({
    mutationFn: (value: unknown) =>
      unwrap(
        api.PUT("/api/v1/settings/{key}", {
          params: { path: { key: setting.key } },
          body: { value },
        }),
      ),
    onSuccess: (s) => {
      qc.setQueryData<SettingOut[]>(["settings"], (old) =>
        old?.map((o) => (o.key === s.key ? s : o)),
      );
      toast.success("Setting saved", { description: setting.label });
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not save."),
  });

  const isDefault = JSON.stringify(setting.value) === JSON.stringify(setting.default);

  return (
    <div className="grid gap-4 px-6 py-5 md:grid-cols-[1fr_minmax(0,22rem)]">
      <div>
        <div className="flex items-center gap-2">
          <p className="font-medium text-slate-900">{setting.label}</p>
          {isDefault ? <Badge>Default</Badge> : <Badge tone="brand">Changed</Badge>}
        </div>
        <p className="mt-0.5 text-sm text-slate-500">{setting.description}</p>
        {setting.updated_at && (
          <p className="mt-1 text-[12px] text-slate-400">
            Last changed {formatDateTime(setting.updated_at)}
          </p>
        )}
      </div>

      {setting.kind === "choice" && (
        <div role="radiogroup" aria-label={setting.label} className="space-y-2">
          {setting.choices.map((c) => {
            const selected = setting.value === c.value;
            return (
              <button
                key={c.value}
                type="button"
                role="radio"
                aria-checked={selected}
                disabled={save.isPending}
                onClick={() => !selected && save.mutate(c.value)}
                className={`relative flex w-full items-center gap-3 rounded-xl border px-3.5 py-2.5 text-left text-sm transition-all ${
                  selected
                    ? "border-brand-400 bg-brand-50/80 text-brand-900 shadow-[0_4px_14px_-8px] shadow-brand-600/50"
                    : "border-slate-200/80 bg-white/50 text-slate-700 hover:border-brand-200 hover:bg-white/80"
                }`}
              >
                <span
                  className={`grid size-4 shrink-0 place-items-center rounded-full border ${
                    selected ? "border-brand-600 bg-brand-600 text-white" : "border-slate-300"
                  }`}
                >
                  {selected && <Check className="size-2.5" strokeWidth={4} />}
                </span>
                {c.label}
              </button>
            );
          })}
        </div>
      )}

      {setting.kind === "bool" && (
        <div className="flex items-center md:justify-end">
          <Switch
            checked={setting.value === true}
            onCheckedChange={(v) => save.mutate(v)}
            disabled={save.isPending}
          />
        </div>
      )}

      {setting.kind === "int" && (
        <form
          className="flex items-center gap-2 md:justify-end"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate(Number(draft));
          }}
        >
          <Input
            aria-label={setting.label}
            inputMode="numeric"
            className="w-28"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
          <button type="submit" className="text-sm font-medium text-brand-700 hover:text-brand-800">
            Save
          </button>
        </form>
      )}
    </div>
  );
}
