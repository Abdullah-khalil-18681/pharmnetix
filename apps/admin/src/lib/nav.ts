import {
  BookOpenText,
  Boxes,
  ClipboardCheck,
  FileScan,
  LayoutDashboard,
  Package,
  ReceiptText,
  ScrollText,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Truck,
  Users,
  type LucideIcon,
} from "lucide-react";

export type NavSection = "Overview" | "Sales" | "Catalogue" | "Inventory" | "Administration";

export type NavItem = {
  to: string;
  label: string;
  description: string;
  icon: LucideIcon;
  section: NavSection;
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
    section: "Overview",
    end: true,
  },
  {
    to: "/pos",
    label: "Counter",
    description: "Sell at the counter: search, bill, take payment",
    icon: ShoppingCart,
    section: "Sales",
    permission: "pos.sell",
    end: true,
  },
  {
    to: "/pos/sales",
    label: "Today's bills",
    description: "Receipts, returns and closing the till",
    icon: ReceiptText,
    section: "Sales",
    permission: "pos.sell",
  },
  {
    to: "/products",
    label: "Products",
    description: "Medicines, prices, barcodes and verified information",
    icon: Package,
    section: "Catalogue",
  },
  {
    to: "/suppliers",
    label: "Suppliers",
    description: "Distributors you buy from",
    icon: Truck,
    section: "Catalogue",
    permission: "suppliers.manage",
  },
  {
    to: "/invoices",
    label: "Supplier invoices",
    description: "Photograph deliveries; check and confirm into stock",
    icon: FileScan,
    section: "Inventory",
    permission: "invoices.capture",
  },
  {
    to: "/inventory",
    label: "Stock",
    description: "Batches, expiry and what is on the shelf",
    icon: Boxes,
    section: "Inventory",
    end: true,
  },
  {
    to: "/inventory/counts",
    label: "Stock counts",
    description: "Count shelves and approve differences",
    icon: ClipboardCheck,
    section: "Inventory",
    permission: "stock.adjust",
  },
  {
    to: "/inventory/ledger",
    label: "Stock ledger",
    description: "Every stock movement, permanently recorded",
    icon: BookOpenText,
    section: "Inventory",
    permission: "stock.adjust",
  },
  {
    to: "/users",
    label: "Staff users",
    description: "Create accounts, assign roles, reset passwords",
    icon: Users,
    section: "Administration",
    permission: "users.manage",
  },
  {
    to: "/roles",
    label: "Roles & permissions",
    description: "Decide what each role may do",
    icon: ShieldCheck,
    section: "Administration",
    permission: "users.manage",
  },
  {
    to: "/audit",
    label: "Audit log",
    description: "Who changed what, and when",
    icon: ScrollText,
    section: "Administration",
    permission: "audit.view",
  },
  {
    to: "/settings",
    label: "Settings",
    description: "Pharmacy rules and limits",
    icon: Settings,
    section: "Administration",
    permission: "settings.manage",
  },
];

export function visibleNav(permissions: readonly string[], items: NavItem[] = NAV): NavItem[] {
  const granted = new Set(permissions);
  return items.filter((item) => !item.permission || granted.has(item.permission));
}

/** Visible items grouped by section, keeping section and item order. */
export function navSections(permissions: readonly string[]): [NavSection, NavItem[]][] {
  const groups = new Map<NavSection, NavItem[]>();
  for (const item of visibleNav(permissions)) {
    groups.set(item.section, [...(groups.get(item.section) ?? []), item]);
  }
  return [...groups.entries()];
}
