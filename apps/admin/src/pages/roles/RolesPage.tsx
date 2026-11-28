import { ApiError, unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  Checkbox,
  GlassCard,
  PageHeader,
  Skeleton,
  springSnappy,
  toast,
  Tooltip,
} from "@pharmnetix/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Info, RotateCcw, Save, ShieldCheck } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Fragment, useMemo, useState } from "react";
import { api, type RoleOut } from "@/lib/api";
import { groupPermissions, ROLE_TONE } from "@/lib/labels";

type Draft = Record<string, Set<string>>;

const toDraft = (roles: RoleOut[]): Draft =>
  Object.fromEntries(roles.map((r) => [r.code, new Set(r.permissions)]));

const sameSet = (a: Set<string>, b: Set<string>) =>
  a.size === b.size && [...a].every((x) => b.has(x));

/** The owner role must always keep users.manage (enforced by the API too). */
const isLocked = (role: string, perm: string) => role === "owner" && perm === "users.manage";

export function RolesPage() {
  const qc = useQueryClient();
  const roles = useQuery({ queryKey: ["roles"], queryFn: () => unwrap(api.GET("/api/v1/roles")) });
  const perms = useQuery({
    queryKey: ["permissions"],
    queryFn: () => unwrap(api.GET("/api/v1/permissions")),
  });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);

  const saved = useMemo(() => (roles.data ? toDraft(roles.data) : null), [roles.data]);
  const current = draft ?? saved;
  const groups = useMemo(() => groupPermissions(perms.data ?? []), [perms.data]);

  const dirtyRoles = useMemo(() => {
    if (!current || !saved || !roles.data) return [];
    return roles.data.filter((r) => {
      const a = current[r.code];
      const b = saved[r.code];
      return a && b && !sameSet(a, b);
    });
  }, [current, saved, roles.data]);

  const toggle = (role: string, perm: string, on: boolean) => {
    if (!current) return;
    const next: Draft = { ...current, [role]: new Set(current[role]) };
    if (on) next[role]?.add(perm);
    else next[role]?.delete(perm);
    setDraft(next);
  };

  const save = async () => {
    if (!current) return;
    setSaving(true);
    try {
      for (const role of dirtyRoles) {
        await unwrap(
          api.PUT("/api/v1/roles/{role_code}/permissions", {
            params: { path: { role_code: role.code } },
            body: { permissions: [...(current[role.code] ?? [])] },
          }),
        );
      }
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["roles"] }),
        qc.invalidateQueries({ queryKey: ["me"] }),
      ]);
      setDraft(null);
      toast.success("Permissions saved", {
        description: "Changes apply on each person's next action. No restart needed.",
      });
    } catch (error) {
      toast.error(error instanceof ApiError ? error.message : "Could not save permissions.");
    } finally {
      setSaving(false);
    }
  };

  const loading = roles.isLoading || perms.isLoading;

  return (
    <div className="pb-24">
      <PageHeader
        icon={ShieldCheck}
        title="Roles & permissions"
        description="Tick what each role may do. The server checks these on every request."
      />

      {loading || !current || !roles.data ? (
        <GlassCard className="space-y-3 p-6">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-8 w-full" />
          ))}
        </GlassCard>
      ) : (
        <GlassCard className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead className="sticky top-0 border-b border-slate-900/[0.06] bg-white/50 backdrop-blur-md">
                <tr>
                  <th className="px-5 py-3.5 text-left text-[12px] font-medium uppercase tracking-wide text-slate-500">
                    Permission
                  </th>
                  {roles.data.map((r) => (
                    <th key={r.code} className="w-32 px-3 py-3.5 text-center">
                      <Badge tone={ROLE_TONE[r.code] ?? "neutral"}>{r.name}</Badge>
                      <p className="mt-1 text-[11px] font-normal text-slate-400">
                        {current[r.code]?.size ?? 0} granted
                      </p>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {groups.map(([group, items]) => (
                  <Fragment key={group}>
                    <tr>
                      <td
                        colSpan={roles.data.length + 1}
                        className="bg-white/30 px-5 pb-2 pt-5 text-[12px] font-semibold uppercase tracking-wide text-brand-700"
                      >
                        {group}
                      </td>
                    </tr>
                    {items.map((p) => (
                      <tr
                        key={p.code}
                        className="border-b border-slate-900/[0.04] transition-colors hover:bg-white/40"
                      >
                        <td className="px-5 py-2.5">
                          <p className="text-slate-800">{p.description}</p>
                          <p className="font-mono text-[11.5px] text-slate-400">{p.code}</p>
                        </td>
                        {roles.data.map((r) => {
                          const locked = isLocked(r.code, p.code);
                          const box = (
                            <Checkbox
                              checked={current[r.code]?.has(p.code) ?? false}
                              onCheckedChange={(on) => toggle(r.code, p.code, on)}
                              locked={locked}
                              label={`${r.name}: ${p.description}`}
                            />
                          );
                          return (
                            <td key={r.code} className="px-3 py-2.5">
                              <div className="flex justify-center">
                                {locked ? (
                                  <Tooltip content="The owner always keeps this, so the system can never be locked out.">
                                    <span>{box}</span>
                                  </Tooltip>
                                ) : (
                                  box
                                )}
                              </div>
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        </GlassCard>
      )}

      <AnimatePresence>
        {dirtyRoles.length > 0 && (
          <motion.div
            initial={{ y: 80, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: 80, opacity: 0 }}
            transition={springSnappy}
            className="fixed inset-x-0 bottom-6 z-40 flex justify-center px-4"
          >
            <div className="glass-strong flex flex-wrap items-center gap-3 rounded-2xl py-2.5 pl-4 pr-2.5">
              <Info className="size-4 text-brand-600" />
              <p className="text-sm text-slate-700">
                Unsaved changes for{" "}
                <span className="font-medium">{dirtyRoles.map((r) => r.name).join(", ")}</span>
              </p>
              <Button variant="ghost" size="sm" icon={RotateCcw} onClick={() => setDraft(null)}>
                Discard
              </Button>
              <Button size="sm" icon={Save} loading={saving} onClick={save}>
                Save changes
              </Button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
