import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Dialog as RDialog } from "radix-ui";
import type { ReactNode } from "react";
import { cn } from "./cn";

type SheetProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
};

/** Side panel for longer forms (e.g. a product). Slides in from the right; focus is trapped. */
export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  className,
}: SheetProps) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <RDialog.Portal forceMount>
            <RDialog.Overlay asChild forceMount>
              <motion.div
                className="fixed inset-0 z-50 bg-slate-900/20 backdrop-blur-[2px]"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
              />
            </RDialog.Overlay>
            <RDialog.Content asChild forceMount aria-describedby={description ? undefined : ""}>
              <motion.div
                className={cn(
                  "glass-strong fixed inset-y-2 right-2 z-50 flex w-[min(640px,calc(100vw-1rem))] flex-col rounded-glass",
                  className,
                )}
                initial={{ x: "105%" }}
                animate={{ x: 0 }}
                exit={{ x: "105%", transition: { duration: 0.2 } }}
                transition={{ type: "spring", stiffness: 380, damping: 38 }}
              >
                <div className="flex items-start justify-between gap-4 border-b border-slate-900/[0.06] px-6 py-5">
                  <div className="min-w-0">
                    <RDialog.Title className="truncate text-lg font-semibold tracking-tight text-slate-900">
                      {title}
                    </RDialog.Title>
                    {description && (
                      <RDialog.Description asChild>
                        <div className="mt-1 text-sm text-slate-500">{description}</div>
                      </RDialog.Description>
                    )}
                  </div>
                  <RDialog.Close
                    className="grid size-8 shrink-0 place-items-center rounded-lg text-slate-400 transition-colors hover:bg-white/70 hover:text-slate-700"
                    aria-label="Close"
                  >
                    <X className="size-4" />
                  </RDialog.Close>
                </div>
                <div className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</div>
                {footer && (
                  <div className="flex justify-end gap-2 border-t border-slate-900/[0.06] px-6 py-4">
                    {footer}
                  </div>
                )}
              </motion.div>
            </RDialog.Content>
          </RDialog.Portal>
        )}
      </AnimatePresence>
    </RDialog.Root>
  );
}
