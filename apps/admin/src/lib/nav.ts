import { LayoutDashboard, ScrollText, ShieldCheck, Users, type LucideIcon } from "lucide-react";

export type NavItem = {
  to: string;
  label: string;
  description: string;
  icon: LucideIcon;
  /** Permission needed to see the item; the server enforces the same rule on the API. */
  permission?: string;
  end?: boolean;
};

export const NAV: NavItem[] = [
  {
    to: "/",
    label: "Dashboard",
    description: "Today at a glance",
    icon: LayoutDashboard,
    end: true,
  },
  {
    to: "/users",
    label: "Staff users",
    description: "Create accounts, assign roles, reset passwords",
    icon: Users,
    permission: "users.manage",
  },
  {
    to: "/roles",
    label: "Roles & permissions",
    description: "Decide what each role may do",
    icon: ShieldCheck,
    permission: "users.manage",
  },
  {
    to: "/audit",
    label: "Audit log",
    description: "Who changed what, and when",
    icon: ScrollText,
    permission: "audit.view",
  },
];

export function visibleNav(permissions: readonly string[], items: NavItem[] = NAV): NavItem[] {
  const granted = new Set(permissions);
  return items.filter((item) => !item.permission || granted.has(item.permission));
}
