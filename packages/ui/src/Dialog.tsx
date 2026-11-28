import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Dialog as RDialog } from "radix-ui";
import type { ReactNode } from "react";
import { cn } from "./cn";
import { springSnappy } from "./motion";

type DialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
  className?: string;
};

/** Accessible modal (Radix: focus trap, Esc, aria) with a frosted panel that springs in. */
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  className,
}: DialogProps) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <RDialog.Portal forceMount>
            <RDialog.Overlay asChild forceMount>
              <motion.div
                className="fixed inset-0 z-50 bg-slate-900/25 backdrop-blur-[3px]"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.2 }}
              />
            </RDialog.Overlay>
            <div className="pointer-events-none fixed inset-0 z-50 grid place-items-center p-4">
              <RDialog.Content asChild forceMount aria-describedby={description ? undefined : ""}>
                <motion.div
                  className={cn(
                    "glass-strong pointer-events-auto w-full max-w-md rounded-glass p-6",
                    className,
                  )}
                  initial={{ opacity: 0, y: 14, scale: 0.97 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: 8, scale: 0.98, transition: { duration: 0.15 } }}
                  transition={springSnappy}
                >
                  <div className="mb-5 flex items-start justify-between gap-4">
                    <div>
                      <RDialog.Title className="text-[17px] font-semibold tracking-tight text-slate-900">
                        {title}
                      </RDialog.Title>
                      {description && (
                        <RDialog.Description className="mt-1 text-sm text-slate-500">
                          {description}
                        </RDialog.Description>
                      )}
                    </div>
                    <RDialog.Close
                      className="-mr-1.5 -mt-1 grid size-8 place-items-center rounded-lg text-slate-400 transition-colors hover:bg-white/70 hover:text-slate-700"
                      aria-label="Close"
                    >
                      <X className="size-4" />
                    </RDialog.Close>
                  </div>
                  {children}
                  {footer && <div className="mt-6 flex justify-end gap-2">{footer}</div>}
                </motion.div>
              </RDialog.Content>
            </div>
          </RDialog.Portal>
        )}
      </AnimatePresence>
    </RDialog.Root>
  );
}
