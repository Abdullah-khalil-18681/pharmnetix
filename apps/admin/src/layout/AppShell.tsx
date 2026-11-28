import { Backdrop, cn, Tooltip } from "@pharmnetix/ui";
import { KeyRound, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Pill, X } from "lucide-react";
import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import { useState, type ReactNode } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useMe, useSession } from "@/auth/context";
import { initials } from "@/lib/format";
import { navSections } from "@/lib/nav";
import { ChangePasswordDialog } from "@/pages/account/ChangePasswordDialog";

const COLLAPSE_KEY = "pnx.sidebar.collapsed";

export function AppShell() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(COLLAPSE_KEY) === "1");
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  const toggle = () => {
    setCollapsed((c) => {
      localStorage.setItem(COLLAPSE_KEY, c ? "0" : "1");
      return !c;
    });
  };

  return (
    <div className="min-h-dvh md:flex">
      <Backdrop />

      {/* Mobile top bar */}
      <header className="glass sticky top-0 z-30 flex h-14 items-center justify-between px-4 md:hidden">
        <Brand compact={false} />
        <button
          className="grid size-9 place-items-center rounded-xl text-slate-600 hover:bg-white/70"
          onClick={() => setMobileOpen(true)}
          aria-label="Open menu"
        >
          <Menu className="size-5" />
        </button>
      </header>

      {/* Desktop sidebar */}
      <motion.aside
        animate={{ width: collapsed ? 84 : 264 }}
        transition={{ type: "spring", stiffness: 380, damping: 36 }}
        className="sticky top-0 hidden h-dvh shrink-0 p-3 md:block"
      >
        <Sidebar collapsed={collapsed} onToggle={toggle} />
      </motion.aside>

      {/* Mobile drawer */}
      <AnimatePresence>
        {mobileOpen && (
          <>
            <motion.div
              className="fixed inset-0 z-40 bg-slate-900/25 backdrop-blur-[2px] md:hidden"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMobileOpen(false)}
            />
            <motion.aside
              className="fixed inset-y-0 left-0 z-50 w-72 p-3 md:hidden"
              initial={{ x: "-100%" }}
              animate={{ x: 0 }}
              exit={{ x: "-100%" }}
              transition={{ type: "spring", stiffness: 400, damping: 38 }}
            >
              <Sidebar collapsed={false} onNavigate={() => setMobileOpen(false)}>
                <button
                  className="grid size-8 place-items-center rounded-lg text-slate-500 hover:bg-white/70"
                  onClick={() => setMobileOpen(false)}
                  aria-label="Close menu"
                >
                  <X className="size-4" />
                </button>
              </Sidebar>
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <main className="min-w-0 flex-1 px-4 py-6 md:px-8 md:py-8">
        <motion.div
          key={location.pathname}
          initial={{ opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
          className="mx-auto max-w-6xl"
        >
          <Outlet />
        </motion.div>
      </main>
    </div>
  );
}

function Brand({ compact }: { compact: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <div className="grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-700 text-white shadow-[0_6px_16px_-6px] shadow-brand-700/60">
        <Pill className="size-[18px]" strokeWidth={2} />
      </div>
      {!compact && (
        <div className="leading-tight">
          <p className="text-[15px] font-semibold tracking-tight text-slate-900">PharmNetix</p>
          <p className="text-[11px] font-medium text-slate-500">Pharmacy console</p>
        </div>
      )}
    </div>
  );
}

type SidebarProps = {
  collapsed: boolean;
  onToggle?: () => void;
  onNavigate?: () => void;
  children?: ReactNode;
};

function Sidebar({ collapsed, onToggle, onNavigate, children }: SidebarProps) {
  const me = useMe();
  const { signOut } = useSession();
  const navigate = useNavigate();
  const [pwOpen, setPwOpen] = useState(false);
  const sections = navSections(me.permissions);

  const handleSignOut = async () => {
    await signOut();
    navigate("/login", { replace: true });
  };

  return (
    <div className="glass flex h-full flex-col rounded-glass p-3">
      <div
        className={cn(
          "mb-6 flex items-center justify-between px-1 pt-1",
          collapsed && "justify-center",
        )}
      >
        <Brand compact={collapsed} />
        {children}
      </div>

      <LayoutGroup id="sidebar">
        <nav className="-mx-1 flex-1 space-y-4 overflow-y-auto px-1" aria-label="Main">
          {sections.map(([section, items], index) => (
            <div key={section} className="space-y-1">
              {collapsed ? (
                index > 0 && (
                  <div className="mx-auto mb-2 h-px w-6 bg-slate-900/[0.08]" aria-hidden />
                )
              ) : (
                <p className="px-3 pb-0.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  {section}
                </p>
              )}
              {items.map((item) => {
                const link = (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end ?? false}
                    onClick={onNavigate}
                    className={({ isActive }) =>
                      cn(
                        "relative flex h-10 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors",
                        isActive ? "text-brand-800" : "text-slate-600 hover:text-slate-900",
                        collapsed && "justify-center px-0",
                      )
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {isActive && (
                          <motion.span
                            layoutId="nav-active"
                            className="absolute inset-0 rounded-xl border border-white/80 bg-white/75 shadow-[0_4px_14px_-6px_rgb(15_23_42/0.18)]"
                            transition={{ type: "spring", stiffness: 450, damping: 36 }}
                          />
                        )}
                        {!isActive && (
                          <span className="absolute inset-0 rounded-xl transition-colors hover:bg-white/40" />
                        )}
                        <item.icon className="relative size-[18px] shrink-0" strokeWidth={1.8} />
                        {!collapsed && <span className="relative truncate">{item.label}</span>}
                      </>
                    )}
                  </NavLink>
                );
                return collapsed ? (
                  <Tooltip key={item.to} content={item.label}>
                    <div>{link}</div>
                  </Tooltip>
                ) : (
                  link
                );
              })}
            </div>
          ))}
        </nav>
      </LayoutGroup>

      <div className="mt-4 space-y-2 border-t border-slate-900/[0.06] pt-3">
        <div className={cn("flex items-center gap-2.5 px-1", collapsed && "justify-center px-0")}>
          <div className="grid size-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-100 to-brand-100 text-[13px] font-semibold text-brand-800 ring-1 ring-white">
            {initials(me.full_name)}
          </div>
          {!collapsed && (
            <div className="min-w-0 leading-tight">
              <p className="truncate text-sm font-medium text-slate-800">{me.full_name}</p>
              <p className="truncate text-xs text-slate-500">{me.role.name}</p>
            </div>
          )}
        </div>
        <div className={cn("flex gap-1", collapsed ? "flex-col items-center" : "px-1")}>
          <SideAction label="Change password" icon={KeyRound} onClick={() => setPwOpen(true)} />
          <SideAction label="Sign out" icon={LogOut} onClick={handleSignOut} />
          {onToggle && (
            <SideAction
              label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              icon={collapsed ? PanelLeftOpen : PanelLeftClose}
              onClick={onToggle}
              className={collapsed ? "" : "ml-auto"}
            />
          )}
        </div>
      </div>
      <ChangePasswordDialog open={pwOpen} onOpenChange={setPwOpen} />
    </div>
  );
}

function SideAction({
  label,
  icon: Icon,
  onClick,
  className,
}: {
  label: string;
  icon: typeof LogOut;
  onClick: () => void;
  className?: string;
}) {
  return (
    <Tooltip content={label}>
      <button
        onClick={onClick}
        aria-label={label}
        className={cn(
          "grid size-9 place-items-center rounded-xl text-slate-500 transition-colors hover:bg-white/70 hover:text-slate-900 active:scale-95",
          className,
        )}
      >
        <Icon className="size-[17px]" strokeWidth={1.8} />
      </button>
    </Tooltip>
  );
}
