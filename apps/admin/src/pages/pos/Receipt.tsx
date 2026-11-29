import { Badge, Button, cn, Dialog } from "@pharmnetix/ui";
import { CircleCheck, Printer } from "lucide-react";
import { createPortal } from "react-dom";
import { formatDateTime, formatPKR } from "@/lib/format";
import { PAYMENT_LABEL, type SaleOut } from "@/lib/pos";

/** The receipt body. Screen and paper share it, so the reprint matches the original. */
export function Receipt({ sale, className }: { sale: SaleOut; className?: string }) {
  const p = sale.pharmacy;
  const savings = Number(sale.line_discounts) + Number(sale.bill_discount);
  return (
    <div className={cn("font-mono text-[12px] leading-snug text-slate-800", className)}>
      <div className="text-center">
        <p className="text-[14px] font-bold">{p.name || "Pharmacy"}</p>
        {p.address && <p>{p.address}</p>}
        {p.phone && <p>Tel {p.phone}</p>}
        {p.licence_no && <p>Licence {p.licence_no}</p>}
      </div>
      <Rule />
      <div className="flex justify-between">
        <span>{sale.receipt_no}</span>
        <span>{formatDateTime(sale.created_at)}</span>
      </div>
      <p>Served by {sale.cashier ?? "—"}</p>
      {sale.customer_name && <p>Customer {sale.customer_name}</p>}
      <Rule />
      {sale.lines.map((line) => (
        <div key={line.id} className="mb-1.5">
          <p className="font-semibold">{line.description}</p>
          <div className="flex justify-between">
            <span>
              {line.qty} {line.unit} × {formatPKR(line.unit_price).replace("Rs ", "")}
            </span>
            <span>{formatPKR(line.line_total).replace("Rs ", "")}</span>
          </div>
          {Number(line.discount) > 0 && (
            <p className="text-right">discount −{formatPKR(line.discount).replace("Rs ", "")}</p>
          )}
          <p className="text-[11px] text-slate-500">
            {line.batches
              .map((b) => `Batch ${b.batch_no} exp ${b.expiry_date.slice(0, 7)}`)
              .join(" · ")}
          </p>
          {line.prescription && (
            <p className="text-[11px] text-slate-500">
              Rx {String(line.prescription.prescriber)} for {String(line.prescription.patient)}
            </p>
          )}
          {line.returned_base_qty > 0 && (
            <p className="text-[11px] text-slate-500">
              Returned: {line.returned_base_qty / (line.base_qty / line.qty)} {line.unit}
            </p>
          )}
        </div>
      ))}
      <Rule />
      <Row label="Subtotal" value={sale.subtotal} />
      {Number(sale.line_discounts) > 0 && (
        <Row label="Item discounts" value={`-${sale.line_discounts}`} />
      )}
      {Number(sale.bill_discount) > 0 && (
        <Row label="Bill discount" value={`-${sale.bill_discount}`} />
      )}
      <div className="mt-1 flex justify-between text-[14px] font-bold">
        <span>TOTAL</span>
        <span>{formatPKR(sale.total)}</span>
      </div>
      <Row label={PAYMENT_LABEL[sale.payment_method]} value={sale.amount_received ?? sale.total} />
      {sale.payment_method === "cash" && <Row label="Change" value={sale.change_due ?? "0"} />}
      {Number(sale.refunded) > 0 && <Row label="Refunded" value={`-${sale.refunded}`} />}
      {sale.approved_by && <p className="mt-1">Approved by {sale.approved_by}</p>}
      <Rule />
      {savings > 0 && <p className="text-center">You saved {formatPKR(savings)}</p>}
      <p className="text-center">Prices include all taxes. Never above MRP.</p>
      <p className="text-center">Thank you. Get well soon.</p>
    </div>
  );
}

function Rule() {
  return <div className="my-2 border-t border-dashed border-slate-400" />;
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between">
      <span>{label}</span>
      <span>{value.startsWith("-") ? `−${formatPKR(value.slice(1))}` : formatPKR(value)}</span>
    </div>
  );
}

/** Rendered outside the app root so only the receipt reaches the printer (see styles.css). */
export function PrintableReceipt({ sale }: { sale: SaleOut }) {
  return createPortal(
    <div className="print-root">
      <Receipt sale={sale} className="text-black" />
    </div>,
    document.body,
  );
}

type DialogProps = { sale: SaleOut | null; onClose: () => void; justSold?: boolean };

export function ReceiptDialog({ sale, onClose, justSold = false }: DialogProps) {
  return (
    <Dialog
      open={sale !== null}
      onOpenChange={(o) => !o && onClose()}
      title={justSold ? "Sale complete" : (sale?.receipt_no ?? "Receipt")}
      description={
        justSold && sale
          ? sale.payment_method === "cash"
            ? `Give change: ${formatPKR(sale.change_due)}`
            : `Paid by ${PAYMENT_LABEL[sale.payment_method].toLowerCase()}`
          : undefined
      }
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {justSold ? "Next customer" : "Close"}
          </Button>
          <Button icon={Printer} onClick={() => window.print()} autoFocus>
            Print receipt
          </Button>
        </>
      }
    >
      {sale && (
        <>
          {justSold && (
            <Badge tone="success" icon={CircleCheck} className="mb-3">
              Stock updated · {sale.receipt_no}
            </Badge>
          )}
          <div className="glass-inset max-h-[55vh] overflow-y-auto rounded-xl bg-white/80 p-4">
            <Receipt sale={sale} />
          </div>
          <PrintableReceipt sale={sale} />
        </>
      )}
    </Dialog>
  );
}
