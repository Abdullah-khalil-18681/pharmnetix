import { Check, Lock } from "lucide-react";
import { Checkbox as RCheckbox, Switch as RSwitch, Tooltip as RTooltip } from "radix-ui";
import type { ReactNode } from "react";
import { cn } from "./cn";

type CheckboxProps = {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  disabled?: boolean;
  locked?: boolean;
  label: string;
  className?: string;
};

export function Checkbox({
  checked,
  onCheckedChange,
  disabled,
  locked,
  label,
  className,
}: CheckboxProps) {
  return (
    <RCheckbox.Root
      checked={checked}
      onCheckedChange={(v) => onCheckedChange(v === true)}
      disabled={disabled || locked}
      aria-label={label}
      className={cn(
        "grid size-5 place-items-center rounded-md border transition-all duration-200",
        "border-slate-300/90 bg-white/70 hover:border-brand-400",
        "data-[state=checked]:border-brand-600 data-[state=checked]:bg-brand-600 data-[state=checked]:text-white",
        "disabled:cursor-not-allowed disabled:opacity-60",
        className,
      )}
    >
      <RCheckbox.Indicator>
        {locked ? (
          <Lock className="size-3" strokeWidth={2.6} />
        ) : (
          <Check className="size-3.5" strokeWidth={3} />
        )}
      </RCheckbox.Indicator>
    </RCheckbox.Root>
  );
}

type SwitchProps = {
  id?: string;
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  disabled?: boolean;
};

export function Switch({ id, checked, onCheckedChange, disabled }: SwitchProps) {
  return (
    <RSwitch.Root
      id={id}
      checked={checked}
      onCheckedChange={onCheckedChange}
      disabled={disabled}
      className={cn(
        "relative h-6 w-11 shrink-0 rounded-full border border-slate-300/70 bg-slate-300/60 transition-colors duration-200",
        "data-[state=checked]:border-brand-600 data-[state=checked]:bg-brand-600 disabled:opacity-50",
      )}
    >
      <RSwitch.Thumb className="block size-5 translate-x-0.5 rounded-full bg-white shadow-md transition-transform duration-200 ease-out-soft data-[state=checked]:translate-x-[1.3rem]" />
    </RSwitch.Root>
  );
}

export function Tooltip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <RTooltip.Provider delayDuration={250}>
      <RTooltip.Root>
        <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
        <RTooltip.Portal>
          <RTooltip.Content
            sideOffset={6}
            className="glass-strong z-50 max-w-64 rounded-lg px-2.5 py-1.5 text-[12.5px] text-slate-700"
          >
            {content}
          </RTooltip.Content>
        </RTooltip.Portal>
      </RTooltip.Root>
    </RTooltip.Provider>
  );
}
