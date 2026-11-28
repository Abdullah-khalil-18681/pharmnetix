import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError, unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  Field,
  Input,
  listContainer,
  listItem,
  PageHeader,
  rowClass,
  Select,
  Skeleton,
  Switch,
  Table,
  TD,
  Textarea,
  TH,
  THead,
  toast,
} from "@pharmnetix/ui";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, Mail, Phone, Plus, Search, Truck } from "lucide-react";
import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { api, type SupplierOut } from "@/lib/api";
import { useDebounced } from "@/lib/useDebounced";

type Status = "all" | "active" | "inactive";

export function SuppliersPage() {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<Status>("active");
  const [dialog, setDialog] = useState<{ open: boolean; supplier: SupplierOut | null }>({
    open: false,
    supplier: null,
  });
  const q = useDebounced(search.trim());

  const { data, isLoading } = useQuery({
    queryKey: ["suppliers", { q, status }],
    queryFn: () =>
      unwrap(api.GET("/api/v1/suppliers", { params: { query: { q: q || undefined, status } } })),
    placeholderData: keepPreviousData,
  });
  const items = data ?? [];

  return (
    <>
      <PageHeader
        icon={Truck}
        title="Suppliers"
        description="Distributors you buy from. Invoices and reorder lists are grouped by supplier."
        actions={
          <Button icon={Plus} onClick={() => setDialog({ open: true, supplier: null })}>
            New supplier
          </Button>
        }
      />

      <div className="glass mb-4 grid gap-3 rounded-glass p-4 sm:grid-cols-[2fr_1fr]">
        <Input
          icon={Search}
          placeholder="Search name, contact or phone"
          aria-label="Search suppliers"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Select
          aria-label="Status"
          value={status}
          onChange={(e) => setStatus(e.target.value as Status)}
        >
          <option value="active">Active</option>
          <option value="inactive">Inactive</option>
          <option value="all">All</option>
        </Select>
      </div>

      <Table>
        <THead>
          <tr>
            <TH>Supplier</TH>
            <TH>Contact</TH>
            <TH>Terms</TH>
            <TH>Lead time</TH>
            <TH>Status</TH>
          </tr>
        </THead>
        {isLoading ? (
          <tbody>
            {Array.from({ length: 4 }, (_, i) => (
              <tr key={i} className={rowClass}>
                <TD colSpan={5}>
                  <Skeleton className="h-9 w-full" />
                </TD>
              </tr>
            ))}
          </tbody>
        ) : (
          <motion.tbody
            key={`${q}-${status}`}
            variants={listContainer}
            initial="hidden"
            animate="show"
          >
            {items.map((s) => (
              <motion.tr
                key={s.id}
                variants={listItem}
                className={`${rowClass} cursor-pointer`}
                onClick={() => setDialog({ open: true, supplier: s })}
              >
                <TD>
                  <p className="font-medium text-slate-900">{s.name}</p>
                  {s.contact_person && (
                    <p className="text-[13px] text-slate-500">{s.contact_person}</p>
                  )}
                </TD>
                <TD className="space-y-0.5 text-[13px] text-slate-600">
                  {s.phone && (
                    <p className="flex items-center gap-1.5">
                      <Phone className="size-3.5 text-slate-400" /> {s.phone}
                    </p>
                  )}
                  {s.email && (
                    <p className="flex items-center gap-1.5">
                      <Mail className="size-3.5 text-slate-400" /> {s.email}
                    </p>
                  )}
                </TD>
                <TD className="text-slate-600">{s.payment_terms ?? "—"}</TD>
                <TD>
                  <span className="inline-flex items-center gap-1.5 text-slate-600">
                    <Clock className="size-3.5 text-slate-400" />
                    {s.lead_time_days} {s.lead_time_days === 1 ? "day" : "days"}
                  </span>
                </TD>
                <TD>
                  {s.is_active ? <Badge tone="success">Active</Badge> : <Badge>Inactive</Badge>}
                </TD>
              </motion.tr>
            ))}
          </motion.tbody>
        )}
      </Table>
      {!isLoading && items.length === 0 && (
        <EmptyState icon={q ? Search : Truck} title={q ? "No suppliers match" : "No suppliers yet"}>
          {!q && "Add the distributors you buy from; invoice scanning will match against them."}
        </EmptyState>
      )}

      <SupplierDialog
        open={dialog.open}
        supplier={dialog.supplier}
        onClose={() => setDialog((d) => ({ ...d, open: false }))}
      />
    </>
  );
}

const schema = z.object({
  name: z.string().trim().min(1, "Enter the supplier's name.").max(120),
  contact_person: z.string().trim().max(120),
  phone: z
    .string()
    .trim()
    .refine((v) => v === "" || /^[0-9+\-() ]{7,30}$/.test(v), "Digits, spaces, + - ( ) only."),
  email: z
    .string()
    .trim()
    .refine((v) => v === "" || z.email().safeParse(v).success, "Enter a valid email address."),
  address: z.string().trim().max(2000),
  payment_terms: z.string().trim().max(120),
  lead_time_days: z.string().regex(/^\d{1,3}$/, "Days, 0–365."),
  notes: z.string().trim().max(2000),
  is_active: z.boolean(),
});
type Values = z.infer<typeof schema>;

const blank: Values = {
  name: "",
  contact_person: "",
  phone: "",
  email: "",
  address: "",
  payment_terms: "",
  lead_time_days: "3",
  notes: "",
  is_active: true,
};

function SupplierDialog({
  open,
  supplier,
  onClose,
}: {
  open: boolean;
  supplier: SupplierOut | null;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: blank });
  const { errors } = form.formState;

  useEffect(() => {
    if (!open) return;
    form.reset(
      supplier
        ? {
            name: supplier.name,
            contact_person: supplier.contact_person ?? "",
            phone: supplier.phone ?? "",
            email: supplier.email ?? "",
            address: supplier.address ?? "",
            payment_terms: supplier.payment_terms ?? "",
            lead_time_days: String(supplier.lead_time_days),
            notes: supplier.notes ?? "",
            is_active: supplier.is_active,
          }
        : blank,
    );
  }, [open, supplier, form]);

  const save = useMutation({
    mutationFn: (v: Values) => {
      const body = {
        name: v.name,
        contact_person: v.contact_person || null,
        phone: v.phone || null,
        email: v.email || null,
        address: v.address || null,
        payment_terms: v.payment_terms || null,
        lead_time_days: Number(v.lead_time_days),
        notes: v.notes || null,
      };
      return supplier
        ? unwrap(
            api.PATCH("/api/v1/suppliers/{supplier_id}", {
              params: { path: { supplier_id: supplier.id } },
              body: { ...body, is_active: v.is_active },
            }),
          )
        : unwrap(api.POST("/api/v1/suppliers", { body }));
    },
    onSuccess: (s) => {
      qc.invalidateQueries({ queryKey: ["suppliers"] });
      toast.success(supplier ? "Supplier saved" : "Supplier added", { description: s.name });
      onClose();
    },
    onError: (e) => {
      if (!(e instanceof ApiError)) return toast.error("Could not save.");
      if (e.status === 409) return form.setError("name", { message: e.message });
      let placed = false;
      for (const d of e.details) {
        if (d.field && d.field in blank) {
          form.setError(d.field as keyof Values, { message: d.issue ?? e.message });
          placed = true;
        }
      }
      if (!placed) toast.error(e.message);
    },
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title={supplier ? "Edit supplier" : "New supplier"}
      className="max-w-xl"
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="supplier-form" loading={save.isPending}>
            {supplier ? "Save changes" : "Add supplier"}
          </Button>
        </>
      }
    >
      <form
        id="supplier-form"
        noValidate
        className="grid gap-4 sm:grid-cols-2"
        onSubmit={form.handleSubmit((v) => save.mutate(v))}
      >
        <Field label="Name" htmlFor="s-name" error={errors.name?.message} className="sm:col-span-2">
          <Input id="s-name" {...form.register("name")} aria-invalid={!!errors.name} />
        </Field>
        <Field label="Contact person" htmlFor="s-contact" error={errors.contact_person?.message}>
          <Input id="s-contact" {...form.register("contact_person")} />
        </Field>
        <Field label="Phone" htmlFor="s-phone" error={errors.phone?.message}>
          <Input
            id="s-phone"
            inputMode="tel"
            {...form.register("phone")}
            aria-invalid={!!errors.phone}
          />
        </Field>
        <Field label="Email" htmlFor="s-email" error={errors.email?.message}>
          <Input
            id="s-email"
            inputMode="email"
            {...form.register("email")}
            aria-invalid={!!errors.email}
          />
        </Field>
        <Field label="Payment terms" htmlFor="s-terms" error={errors.payment_terms?.message}>
          <Input id="s-terms" placeholder="30 days credit" {...form.register("payment_terms")} />
        </Field>
        <Field
          label="Lead time (days)"
          htmlFor="s-lead"
          error={errors.lead_time_days?.message}
          hint="Order to delivery; used for reorder advice."
        >
          <Input id="s-lead" inputMode="numeric" {...form.register("lead_time_days")} />
        </Field>
        <Field
          label="Address"
          htmlFor="s-address"
          error={errors.address?.message}
          className="sm:col-span-2"
        >
          <Textarea id="s-address" rows={2} {...form.register("address")} />
        </Field>
        <Field
          label="Notes"
          htmlFor="s-notes"
          error={errors.notes?.message}
          className="sm:col-span-2"
        >
          <Textarea id="s-notes" rows={2} {...form.register("notes")} />
        </Field>
        {supplier && (
          <div className="glass-inset flex items-center justify-between rounded-xl px-4 py-3 sm:col-span-2">
            <div>
              <label htmlFor="s-active" className="text-sm font-medium text-slate-800">
                Active supplier
              </label>
              <p className="text-[12.5px] text-slate-500">
                Inactive suppliers are hidden from new invoices.
              </p>
            </div>
            <Controller
              control={form.control}
              name="is_active"
              render={({ field }) => (
                <Switch id="s-active" checked={field.value} onCheckedChange={field.onChange} />
              )}
            />
          </div>
        )}
      </form>
    </Dialog>
  );
}
