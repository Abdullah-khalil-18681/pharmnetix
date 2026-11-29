import { unwrap } from "@pharmnetix/api-client";
import { Badge, Button, Dialog, Field, Input, Select } from "@pharmnetix/ui";
import { useQuery } from "@tanstack/react-query";
import { FileSignature, ShieldAlert } from "lucide-react";
import { useState } from "react";
import { api } from "@/lib/api";
import { formatPKR } from "@/lib/format";
import type { CartItem } from "@/lib/pos";

type Props = {
  item: CartItem | null;
  onClose: () => void;
  onSave: (item: CartItem) => void;
};

/** Per-line options: discount, a different batch (with reason) and prescription details. */
export function LineDialog({ item, onClose, onSave }: Props) {
  return (
    <Dialog
      open={item !== null}
      onOpenChange={(o) => !o && onClose()}
      title={item?.name ?? "Line"}
      description="Discount, batch and prescription for this line."
      className="max-w-lg"
    >
      {item && <LineForm key={item.key} item={item} onClose={onClose} onSave={onSave} />}
    </Dialog>
  );
}

function LineForm({ item, onClose, onSave }: Props & { item: CartItem }) {
  const [discount, setDiscount] = useState(item.discount);
  const [batchId, setBatchId] = useState(item.batch_id ? String(item.batch_id) : "");
  const [reason, setReason] = useState(item.batch_reason ?? "");
  const [prescriber, setPrescriber] = useState(item.prescription?.prescriber ?? "");
  const [patient, setPatient] = useState(item.prescription?.patient ?? "");
  const [reference, setReference] = useState(item.prescription?.reference ?? "");
  const [tried, setTried] = useState(false);

  const { data: batches } = useQuery({
    queryKey: ["batches", item.product_id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inventory/products/{product_id}/batches", {
          params: { path: { product_id: item.product_id } },
        }),
      ),
  });
  const sellable = (batches ?? [])
    .filter((b) => b.qty_on_hand > 0 && b.expiry_status !== "expired")
    .sort((a, b) => a.expiry_date.localeCompare(b.expiry_date));

  const needsRx = item.is_controlled;
  const showRx = item.is_controlled || item.requires_prescription;
  const discountOk = discount.trim() === "" || /^\d+(\.\d{1,2})?$/.test(discount.trim());
  const reasonOk = !batchId || reason.trim().length >= 3;
  const rxOk = !needsRx || (prescriber.trim() !== "" && patient.trim() !== "");

  const save = () => {
    setTried(true);
    if (!discountOk || !reasonOk || !rxOk) return;
    const anyRx = prescriber.trim() || patient.trim();
    onSave({
      ...item,
      discount: discount.trim(),
      batch_id: batchId ? Number(batchId) : null,
      batch_reason: batchId ? reason.trim() : null,
      prescription: anyRx
        ? {
            prescriber: prescriber.trim(),
            patient: patient.trim(),
            reference: reference.trim() || null,
          }
        : null,
    });
    onClose();
  };

  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <Field
        label="Line discount (Rs)"
        htmlFor="l-discount"
        error={tried && !discountOk ? "Enter an amount like 10 or 12.50." : undefined}
        hint="Discounts above the owner's limit need a pharmacist's approval at payment."
      >
        <Input
          id="l-discount"
          inputMode="decimal"
          value={discount}
          onChange={(e) => setDiscount(e.target.value)}
          placeholder="0"
          className="max-w-40"
        />
      </Field>

      <Field
        label="Batch"
        htmlFor="l-batch"
        hint="The earliest-expiring batch is sold first. Choose another only if there is a reason."
      >
        <Select id="l-batch" value={batchId} onChange={(e) => setBatchId(e.target.value)}>
          <option value="">Earliest expiry first (recommended)</option>
          {sellable.map((b) => (
            <option key={b.id} value={b.id}>
              {b.batch_no} · expires {b.expiry_date} · {b.qty_on_hand} {item.base_unit}
            </option>
          ))}
        </Select>
      </Field>
      {batchId && (
        <Field
          label="Reason for choosing this batch"
          htmlFor="l-reason"
          error={tried && !reasonOk ? "Give a short reason." : undefined}
        >
          <Input
            id="l-reason"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="e.g. Customer wants a longer expiry"
            maxLength={200}
          />
        </Field>
      )}

      {showRx && (
        <div className="glass-inset space-y-4 rounded-xl p-4">
          <div className="flex items-center gap-2">
            {needsRx ? (
              <Badge tone="danger" icon={ShieldAlert}>
                Controlled: prescription required
              </Badge>
            ) : (
              <Badge tone="info" icon={FileSignature}>
                Prescription medicine
              </Badge>
            )}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Prescribed by"
              htmlFor="l-doc"
              error={tried && needsRx && !prescriber.trim() ? "Required." : undefined}
            >
              <Input
                id="l-doc"
                value={prescriber}
                onChange={(e) => setPrescriber(e.target.value)}
                placeholder="Dr. name"
                maxLength={120}
              />
            </Field>
            <Field
              label="Patient"
              htmlFor="l-patient"
              error={tried && needsRx && !patient.trim() ? "Required." : undefined}
            >
              <Input
                id="l-patient"
                value={patient}
                onChange={(e) => setPatient(e.target.value)}
                maxLength={120}
              />
            </Field>
          </div>
          <Field label="Prescription no. (optional)" htmlFor="l-ref">
            <Input
              id="l-ref"
              value={reference}
              onChange={(e) => setReference(e.target.value)}
              maxLength={60}
              className="max-w-60"
            />
          </Field>
        </div>
      )}

      <div className="flex items-center justify-between gap-3 pt-1">
        <p className="text-[13px] text-slate-500">
          {item.qty} {item.unit} · {formatPKR(item.units.find((u) => u.unit === item.unit)?.price)}{" "}
          each
        </p>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit">Apply</Button>
        </div>
      </div>
    </form>
  );
}
