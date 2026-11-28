import type { LucideIcon } from "lucide-react";
import { motion } from "motion/react";
import type { ComponentProps, ReactNode } from "react";
import { cn } from "./cn";
import { fadeUp } from "./motion";

export function GlassCard({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("glass rounded-glass", className)} {...props} />;
}

type PageHeaderProps = {
  title: string;
  description?: string;
  icon?: LucideIcon;
  actions?: ReactNode;
};

export function PageHeader({ title, description, icon: Icon, actions }: PageHeaderProps) {
  return (
    <motion.header {...fadeUp} className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="flex items-center gap-3.5">
        {Icon && (
          <div className="glass grid size-11 place-items-center rounded-2xl text-brand-700">
            <Icon className="size-5" strokeWidth={1.8} aria-hidden />
          </div>
        )}
        <div>
          <h1 className="text-[22px] font-semibold tracking-tight text-slate-900">{title}</h1>
          {description && <p className="mt-0.5 text-sm text-slate-500">{description}</p>}
        </div>
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </motion.header>
  );
}

type EmptyStateProps = { icon: LucideIcon; title: string; children?: ReactNode };

export function EmptyState({ icon: Icon, title, children }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <div className="glass-inset mb-3 grid size-12 place-items-center rounded-2xl text-slate-400">
        <Icon className="size-5" strokeWidth={1.8} aria-hidden />
      </div>
      <p className="font-medium text-slate-700">{title}</p>
      {children && <div className="mt-1 max-w-sm text-sm text-slate-500">{children}</div>}
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-slate-300/30", className)} aria-hidden />;
}

/** Calm gradient mesh behind the glass. Blobs drift slowly unless reduced motion is on. */
export function Backdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute inset-0 bg-gradient-to-br from-slate-50 via-brand-50/70 to-indigo-50/80" />
      <div className="absolute -left-32 -top-40 size-[34rem] rounded-full bg-brand-300/35 blur-3xl motion-safe:animate-[drift_22s_ease-in-out_infinite]" />
      <div className="absolute -right-40 top-1/4 size-[30rem] rounded-full bg-indigo-300/30 blur-3xl motion-safe:animate-[drift_26s_ease-in-out_infinite_reverse]" />
      <div className="absolute -bottom-48 left-1/3 size-[28rem] rounded-full bg-sky-200/40 blur-3xl motion-safe:animate-[drift_30s_ease-in-out_infinite]" />
    </div>
  );
}
