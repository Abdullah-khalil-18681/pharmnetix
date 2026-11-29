import { ApiError, unwrap } from "@pharmnetix/api-client";
import { Button, cn, Dialog, Field, Input, PasswordInput } from "@pharmnetix/ui";
import { useMutation } from "@tanstack/react-query";
import { Banknote, CreditCard, KeyRound, Smartphone, type LucideIcon } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { api } from "@/lib/api";
import { formatPKR } from "@/lib/format";
import {
  cashSuggestions,
  changeDue,
  PAYMENT_LABEL,
  type CartState,
  type PaymentMethod,
  type Quote,
  type SaleOut,
  toCart,
} from "@/lib/pos";

const METHODS: { value: PaymentMethod; icon: LucideIcon }[] = [
  { value: "cash", icon: Banknote },
  { value: "card", icon: CreditCard },
  { value: "wallet", icon: Smartphone },
];

type Props = {
  open: boolean;
  cart: CartState;
  quote: Quote;
  onClose: () => void;
  onSold: (sale: SaleOut) => void;
};

export function CheckoutDialog({ open, cart, quote, onClose, onSold }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Take payment"
      description={`${quote.lines.length} item${quote.lines.length === 1 ? "" : "s"}${
        cart.customer_name.trim() ? ` · ${cart.customer_name.trim()}` : ""
      }`}
      className="max-w-md"
    >
      {open && <CheckoutForm cart={cart} quote={quote} onClose={onClose} onSold={onSold} />}
    </Dialog>
  );
}

function CheckoutForm({ cart, quote, onClose, onSold }: Omit<Props, "open">) {
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const [received, setReceived] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const needsApproval = quote.approval_needed.length > 0;
  const change = changeDue(quote.total, received);
  const cashShort = method === "cash" && change === null;

  const sell = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/pos/sales", {
          body: {
            ...toCart(cart),
            payment_method: method,
            amount_received: method === "cash" ? received.trim() : null,
            approval: needsApproval ? { username: username.trim(), password } : null,
            hold_id: cart.hold_id,
          },
        }),
      ),
    onSuccess: onSold,
    onError: (e) => {
      if (
        e instanceof ApiError &&
        (e.code === "approval_rejected" || e.code === "approval_required")
      ) {
        setApprovalError(e.message);
        setPassword("");
      }
    },
  });
  const otherError =
    sell.error && !(sell.error instanceof ApiError && sell.error.code.startsWith("approval"))
      ? sell.error instanceof ApiError
        ? sell.error.message
        : "Could not complete the sale. Check the connection and try again."
      : null;
  const canSubmit =
    !cashShort &&
    (!needsApproval || (username.trim() !== "" && password !== "")) &&
    !sell.isPending;

  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (canSubmit) sell.mutate();
      }}
    >
      <div className="glass-inset rounded-xl px-4 py-3 text-center">
        <p className="text-[12px] font-medium uppercase tracking-wide text-slate-500">To pay</p>
        <p className="text-3xl font-semibold tracking-tight text-slate-900 tabular-nums">
          {formatPKR(quote.total)}
        </p>
      </div>

      <div role="radiogroup" aria-label="Payment method" className="grid grid-cols-3 gap-2">
        {METHODS.map(({ value, icon: Icon }) => (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={method === value}
            onClick={() => setMethod(value)}
            className={cn(
              "relative flex flex-col items-center gap-1 rounded-xl px-2 py-2.5 text-[12px] font-medium transition-colors",
              method === value
                ? "text-brand-800"
                : "glass-inset text-slate-600 hover:text-slate-900",
            )}
          >
            {method === value && (
              <motion.span
                layoutId="pay-method"
                className="absolute inset-0 rounded-xl border border-brand-300 bg-brand-50/90"
                transition={{ type: "spring", stiffness: 500, damping: 35 }}
              />
            )}
            <Icon className="relative size-5" />
            <span className="relative text-center leading-tight">{PAYMENT_LABEL[value]}</span>
          </button>
        ))}
      </div>

      {method === "cash" && (
        <div className="space-y-2">
          <Field label="Cash received (Rs)" htmlFor="co-cash">
            <Input
              id="co-cash"
              inputMode="decimal"
              autoFocus
              value={received}
              onChange={(e) => setReceived(e.target.value)}
              className="text-lg tabular-nums"
            />
          </Field>
          <div className="flex flex-wrap gap-2">
            {cashSuggestions(quote.total).map((v) => (
              <Button key={v} variant="secondary" size="sm" onClick={() => setReceived(String(v))}>
                {v.toLocaleString("en-PK")}
              </Button>
            ))}
          </div>
          <p
            className={cn(
              "text-sm font-medium tabular-nums",
              change === null ? "text-slate-400" : "text-emerald-700",
            )}
            aria-live="polite"
          >
            {change === null ? "Enter at least the total." : `Change: ${formatPKR(change)}`}
          </p>
        </div>
      )}

      {needsApproval && (
        <div className="space-y-3 rounded-xl border border-amber-200/80 bg-amber-50/70 p-4">
          <div className="flex items-start gap-2 text-[13px] text-amber-900">
            <KeyRound className="mt-0.5 size-4 shrink-0" />
            <div>
              <p className="font-medium">A pharmacist or owner must approve:</p>
              <ul className="mt-1 list-disc pl-4">
                {quote.approval_needed.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Their username" htmlFor="co-user">
              <Input
                id="co-user"
                autoComplete="off"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
            </Field>
            <Field label="Their password" htmlFor="co-pass" error={approvalError ?? undefined}>
              <PasswordInput
                id="co-pass"
                autoComplete="off"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
          </div>
        </div>
      )}

      {otherError && (
        <p className="rounded-xl border border-rose-200/80 bg-rose-50/80 px-3 py-2 text-[13px] text-rose-700">
          {otherError}
        </p>
      )}

      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          Back to bill
        </Button>
        <Button type="submit" size="lg" disabled={!canSubmit} loading={sell.isPending}>
          Complete sale
        </Button>
      </div>
    </form>
  );
}
