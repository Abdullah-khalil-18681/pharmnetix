import { Toaster as Sonner } from "sonner";

export function Toaster() {
  return (
    <Sonner
      position="top-right"
      gap={10}
      toastOptions={{
        classNames: {
          toast:
            "glass-strong! rounded-2xl! border-white/80! font-sans! text-slate-800! shadow-[var(--shadow-glass-lg)]!",
          description: "text-slate-500!",
        },
      }}
    />
  );
}
