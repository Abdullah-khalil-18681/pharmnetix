import { cva, type VariantProps } from "class-variance-authority";
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "./cn";

const badge = cva(
  "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[12px] font-medium leading-5",
  {
    variants: {
      tone: {
        neutral: "border-slate-200/80 bg-white/60 text-slate-600",
        brand: "border-brand-200/80 bg-brand-50/80 text-brand-800",
        success: "border-emerald-200/80 bg-emerald-50/80 text-emerald-700",
        warning: "border-amber-200/80 bg-amber-50/80 text-amber-800",
        danger: "border-rose-200/80 bg-rose-50/80 text-rose-700",
        info: "border-indigo-200/80 bg-indigo-50/80 text-indigo-700",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

type BadgeProps = VariantProps<typeof badge> & {
  icon?: LucideIcon;
  className?: string;
  children: ReactNode;
};

/** Status label. Always carries text (and usually an icon): never colour alone (SRS 3.1). */
export function Badge({ tone, icon: Icon, className, children }: BadgeProps) {
  return (
    <span className={cn(badge({ tone }), className)}>
      {Icon && <Icon className="size-3.5" strokeWidth={2} aria-hidden />}
      {children}
    </span>
  );
}
