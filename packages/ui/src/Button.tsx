import { cva, type VariantProps } from "class-variance-authority";
import { LoaderCircle, type LucideIcon } from "lucide-react";
import type { ComponentProps } from "react";
import { cn } from "./cn";

const button = cva(
  "inline-flex shrink-0 select-none items-center justify-center gap-2 rounded-xl font-medium " +
    "transition-[background-color,box-shadow,transform,color] duration-200 ease-out-soft " +
    "active:scale-[0.97] disabled:pointer-events-none disabled:opacity-50",
  {
    variants: {
      variant: {
        primary:
          "bg-brand-600 text-white shadow-[0_8px_24px_-10px] shadow-brand-700/70 hover:bg-brand-700",
        secondary: "glass-inset text-slate-700 hover:bg-white/85 hover:text-slate-900",
        ghost: "text-slate-600 hover:bg-white/60 hover:text-slate-900",
        danger:
          "bg-rose-600 text-white shadow-[0_8px_24px_-10px] shadow-rose-700/60 hover:bg-rose-700",
      },
      size: {
        sm: "h-8 px-3 text-[13px]",
        md: "h-10 px-4 text-sm",
        lg: "h-11 px-5 text-[15px]",
        icon: "size-9 text-sm",
      },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export type ButtonProps = ComponentProps<"button"> &
  VariantProps<typeof button> & {
    loading?: boolean;
    icon?: LucideIcon;
  };

export function Button({
  className,
  variant,
  size,
  loading = false,
  icon: Icon,
  disabled,
  children,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(button({ variant, size }), className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? (
        <LoaderCircle className="size-4 animate-spin" aria-hidden />
      ) : (
        Icon && <Icon className="size-4" strokeWidth={1.9} aria-hidden />
      )}
      {children}
    </button>
  );
}
