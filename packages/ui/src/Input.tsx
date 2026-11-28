import { ChevronDown, Eye, EyeOff, type LucideIcon } from "lucide-react";
import { useState, type ComponentProps } from "react";
import { cn } from "./cn";

const fieldBase =
  "glass-inset h-10 w-full rounded-xl px-3 text-sm text-slate-800 placeholder:text-slate-400 " +
  "transition-[border-color,box-shadow,background-color] duration-200 " +
  "focus:border-brand-400 focus:bg-white/80 focus:outline-none focus:ring-4 focus:ring-brand-500/15 " +
  "aria-[invalid=true]:border-rose-400 aria-[invalid=true]:ring-rose-500/15 " +
  "disabled:cursor-not-allowed disabled:opacity-60";

export type InputProps = ComponentProps<"input"> & { icon?: LucideIcon };

export function Input({ className, icon: Icon, ...props }: InputProps) {
  if (!Icon) return <input className={cn(fieldBase, className)} {...props} />;
  return (
    <div className="relative">
      <Icon
        className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400"
        strokeWidth={1.9}
        aria-hidden
      />
      <input className={cn(fieldBase, "pl-9", className)} {...props} />
    </div>
  );
}

export function PasswordInput({ className, ...props }: Omit<InputProps, "type">) {
  const [visible, setVisible] = useState(false);
  const Toggle = visible ? EyeOff : Eye;
  return (
    <div className="relative">
      <Input type={visible ? "text" : "password"} className={cn("pr-10", className)} {...props} />
      <button
        type="button"
        onClick={() => setVisible((v) => !v)}
        className="absolute right-1.5 top-1/2 grid size-7 -translate-y-1/2 place-items-center rounded-lg text-slate-400 transition-colors hover:bg-white/70 hover:text-slate-700"
        aria-label={visible ? "Hide password" : "Show password"}
        tabIndex={-1}
      >
        <Toggle className="size-4" strokeWidth={1.9} />
      </button>
    </div>
  );
}

export function Textarea({ className, ...props }: ComponentProps<"textarea">) {
  return (
    <textarea
      className={cn(fieldBase, "h-auto min-h-24 resize-y py-2.5 leading-relaxed", className)}
      {...props}
    />
  );
}

export function Select({ className, children, ...props }: ComponentProps<"select">) {
  return (
    <div className="relative">
      <select className={cn(fieldBase, "appearance-none pr-9", className)} {...props}>
        {children}
      </select>
      <ChevronDown
        className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-slate-400"
        aria-hidden
      />
    </div>
  );
}
