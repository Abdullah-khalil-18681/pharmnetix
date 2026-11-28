import type { LucideIcon } from "lucide-react";
import { motion } from "motion/react";
import { Tabs as RTabs } from "radix-ui";
import { useId, type ReactNode } from "react";
import { cn } from "./cn";

type Tab = { value: string; label: string; icon?: LucideIcon; disabled?: boolean };

type TabsProps = {
  value: string;
  onValueChange: (value: string) => void;
  tabs: Tab[];
  children: ReactNode;
  className?: string;
};

/** Accessible tabs (Radix: arrow keys, roles) with a sliding glass indicator. */
export function Tabs({ value, onValueChange, tabs, children, className }: TabsProps) {
  const layoutId = useId();
  return (
    <RTabs.Root value={value} onValueChange={onValueChange} className={className}>
      <RTabs.List className="glass-inset mb-5 inline-flex gap-1 rounded-xl p-1">
        {tabs.map((t) => (
          <RTabs.Trigger
            key={t.value}
            value={t.value}
            disabled={t.disabled}
            className={cn(
              "relative flex h-8 items-center gap-1.5 rounded-lg px-3 text-[13px] font-medium transition-colors disabled:opacity-40",
              value === t.value ? "text-slate-900" : "text-slate-500 hover:text-slate-800",
            )}
          >
            {value === t.value && (
              <motion.span
                layoutId={layoutId}
                className="absolute inset-0 rounded-lg bg-white/90 shadow-[0_2px_8px_-3px_rgb(15_23_42/0.2)]"
                transition={{ type: "spring", stiffness: 500, damping: 38 }}
              />
            )}
            {t.icon && <t.icon className="relative size-3.5" strokeWidth={2} />}
            <span className="relative">{t.label}</span>
          </RTabs.Trigger>
        ))}
      </RTabs.List>
      {children}
    </RTabs.Root>
  );
}

export function TabPanel({ value, children }: { value: string; children: ReactNode }) {
  return (
    <RTabs.Content value={value} className="focus-visible:outline-none">
      <motion.div
        initial={{ opacity: 0, y: 4 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2 }}
      >
        {children}
      </motion.div>
    </RTabs.Content>
  );
}
