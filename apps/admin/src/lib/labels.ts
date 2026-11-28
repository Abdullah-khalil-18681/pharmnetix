import {
  Ban,
  KeyRound,
  Lock,
  LogIn,
  LogOut,
  ShieldAlert,
  ShieldCheck,
  UserPen,
  UserPlus,
  type LucideIcon,
} from "lucide-react";

type Tone = "neutral" | "brand" | "success" | "warning" | "danger" | "info";

export const ROLE_TONE: Record<string, Tone> = {
  owner: "brand",
  pharmacist: "info",
  cashier: "neutral",
  inventory_clerk: "warning",
};

export const AUDIT_ACTIONS: Record<string, { label: string; icon: LucideIcon; tone: Tone }> = {
  "auth.login": { label: "Signed in", icon: LogIn, tone: "success" },
  "auth.logout": { label: "Signed out", icon: LogOut, tone: "neutral" },
  "auth.login_failed": { label: "Sign-in failed", icon: Ban, tone: "danger" },
  "auth.account_locked": { label: "Account locked", icon: Lock, tone: "danger" },
  "auth.permission_denied": { label: "Access refused", icon: ShieldAlert, tone: "warning" },
  "auth.password_changed": { label: "Password changed", icon: KeyRound, tone: "info" },
  "user.created": { label: "User created", icon: UserPlus, tone: "brand" },
  "user.updated": { label: "User updated", icon: UserPen, tone: "info" },
  "user.password_reset": { label: "Password reset", icon: KeyRound, tone: "warning" },
  "role.permissions_updated": { label: "Permissions changed", icon: ShieldCheck, tone: "brand" },
};

/** Permission groups for the roles matrix, keyed by the code's prefix. */
const GROUPS: [string, string[]][] = [
  ["Administration", ["users", "settings", "audit", "backup"]],
  ["Catalogue & suppliers", ["catalogue", "suppliers"]],
  ["Invoices & stock", ["invoices", "stock", "reorder"]],
  ["Sales & orders", ["pos", "orders"]],
  ["Reports", ["reports"]],
];

export function groupPermissions<T extends { code: string }>(perms: T[]): [string, T[]][] {
  const out: [string, T[]][] = GROUPS.map(([label]) => [label, []]);
  const other: T[] = [];
  for (const p of perms) {
    const prefix = p.code.split(".")[0] ?? "";
    const index = GROUPS.findIndex(([, prefixes]) => prefixes.includes(prefix));
    const bucket = index >= 0 ? out[index] : undefined;
    if (bucket) bucket[1].push(p);
    else other.push(p);
  }
  if (other.length) out.push(["Other", other]);
  return out.filter(([, items]) => items.length > 0);
}
