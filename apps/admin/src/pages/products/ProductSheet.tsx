import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError, unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  EmptyState,
  Field,
  Input,
  Select,
  Sheet,
  Switch,
  TabPanel,
  Tabs,
  Textarea,
  toast,
} from "@pharmnetix/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowRight,
  BadgeCheck,
  Barcode,
  CircleAlert,
  History,
  Info,
  Plus,
  ScrollText,
  Trash2,
  TriangleAlert,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState, type KeyboardEvent, type ReactNode } from "react";
import { Controller, useFieldArray, useForm, useWatch, type Control } from "react-hook-form";
import { z } from "zod";
import { useSession } from "@/auth/context";
import { api, type ProductOut } from "@/lib/api";
import { capitalise, catalogueMetaQuery, categoriesQuery } from "@/lib/catalogue";
import { formatDateTime, formatPKR } from "@/lib/format";

const money = z
  .string()
  .trim()
  .refine(
    (v) => v === "" || /^\d{1,10}(\.\d{1,2})?$/.test(v),
    "Enter an amount like 140 or 140.50.",
  );

const schema = z
  .object({
    brand_name: z.string().trim().min(1, "Enter the brand name.").max(120),
    generic_name: z.string().trim().min(1, "Enter the generic name.").max(160),
    strength: z.string().trim().min(1, "Enter the strength, e.g. 500 mg.").max(60),
    dosage_form: z.string().min(1, "Choose a form."),
    pack_size: z.string().trim().min(1, "Enter the pack size, e.g. 10x10.").max(60),
    base_unit: z.string().trim().min(1, "Enter the smallest unit sold.").max(30),
    price_unit: z.string(),
    manufacturer: z.string().trim().max(120),
    category_id: z.string(),
    mrp: money,
    retail_price: money,
    reorder_level: z.string().regex(/^\d{1,7}$/, "Enter a whole number."),
    is_controlled: z.boolean(),
    requires_prescription: z.boolean(),
    is_active: z.boolean(),
    barcodes: z.array(z.string()),
    units: z.array(
      z.object({
        name: z.string().trim().min(1, "Name the unit.").max(30),
        factor: z.string().regex(/^\d{1,6}$/, "Whole number."),
      }),
    ),
  })
  .refine((v) => !v.is_active || v.retail_price !== "", {
    path: ["is_active"],
    message: "Set a retail price before making it available for sale.",
  });
type Values = z.infer<typeof schema>;

const EMPTY: Values = {
  brand_name: "",
  generic_name: "",
  strength: "",
  dosage_form: "tablet",
  pack_size: "",
  base_unit: "tablet",
  price_unit: "",
  manufacturer: "",
  category_id: "",
  mrp: "",
  retail_price: "",
  reorder_level: "0",
  is_controlled: false,
  requires_prescription: false,
  is_active: false,
  barcodes: [],
  units: [],
};

function toValues(p: ProductOut): Values {
  return {
    brand_name: p.brand_name,
    generic_name: p.generic_name,
    strength: p.strength,
    dosage_form: p.dosage_form,
    pack_size: p.pack_size,
    base_unit: p.base_unit,
    price_unit: p.price_unit,
    manufacturer: p.manufacturer ?? "",
    category_id: p.category ? String(p.category.id) : "",
    mrp: p.mrp ?? "",
    retail_price: p.retail_price ?? "",
    reorder_level: String(p.reorder_level),
    is_controlled: p.is_controlled,
    requires_prescription: p.requires_prescription,
    is_active: p.is_active,
    barcodes: p.barcodes,
    units: p.units.map((u) => ({ name: u.name, factor: String(u.factor) })),
  };
}

function toBody(v: Values, confirmDuplicate: boolean) {
  return {
    brand_name: v.brand_name,
    generic_name: v.generic_name,
    strength: v.strength,
    dosage_form: v.dosage_form,
    pack_size: v.pack_size,
    base_unit: v.base_unit,
    // "" = automatic: the server prices the largest pack.
    price_unit: v.price_unit || null,
    manufacturer: v.manufacturer || null,
    category_id: v.category_id ? Number(v.category_id) : null,
    mrp: v.mrp || null,
    retail_price: v.retail_price || null,
    reorder_level: Number(v.reorder_level),
    is_controlled: v.is_controlled,
    requires_prescription: v.requires_prescription || v.is_controlled,
    is_active: v.is_active,
    barcodes: v.barcodes,
    units: v.units.map((u) => ({ name: u.name, factor: Number(u.factor) })),
    confirm_duplicate: confirmDuplicate,
  };
}

type UnitChoice = { name: string; factor: number };

/** The base unit plus every named larger unit, smallest first. */
function priceUnitChoices(
  baseUnit: string,
  rows: { name: string; factor: string }[],
): UnitChoice[] {
  const base = baseUnit.trim();
  const larger = rows
    .map((r) => ({ name: r.name.trim(), factor: Number(r.factor) }))
    .filter((r) => r.name && r.name !== base && Number.isInteger(r.factor) && r.factor > 1)
    .sort((a, b) => a.factor - b.factor);
  return base ? [{ name: base, factor: 1 }, ...larger] : larger;
}

function autoPriceUnit(choices: UnitChoice[]): UnitChoice | undefined {
  return choices.at(-1);
}

type Props = { open: boolean; product: ProductOut | null; onClose: () => void };

export function ProductSheet({ open, product, onClose }: Props) {
  return (
    <Sheet
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title={product ? product.brand_name : "New product"}
      description={
        product
          ? `${product.generic_name} · ${product.strength} · ${capitalise(product.dosage_form)}`
          : "Add a medicine or other product to the catalogue."
      }
    >
      {/* Keyed by product: each product gets fresh form and tab state, no reset effects. */}
      <SheetBody key={product?.id ?? "new"} product={product} onClose={onClose} />
    </Sheet>
  );
}

function SheetBody({ product, onClose }: { product: ProductOut | null; onClose: () => void }) {
  const [tab, setTab] = useState("details");
  return (
    <Tabs
      value={tab}
      onValueChange={setTab}
      tabs={[
        { value: "details", label: "Details", icon: Info },
        { value: "info", label: "Medicine info", icon: ScrollText, disabled: !product },
        { value: "prices", label: "Price history", icon: History, disabled: !product },
      ]}
    >
      <TabPanel value="details">
        <DetailsForm product={product} onDone={onClose} />
      </TabPanel>
      {product && (
        <>
          <TabPanel value="info">
            <InfoPanel product={product} />
          </TabPanel>
          <TabPanel value="prices">
            <PriceHistory productId={product.id} />
          </TabPanel>
        </>
      )}
    </Tabs>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="space-y-4">
      <h3 className="text-[12px] font-semibold uppercase tracking-wide text-brand-700">{title}</h3>
      {children}
    </section>
  );
}

function DetailsForm({ product, onDone }: { product: ProductOut | null; onDone: () => void }) {
  const qc = useQueryClient();
  const { can } = useSession();
  const canEdit = can("catalogue.edit");
  const canPrice = can("catalogue.edit_prices");
  const { data: meta } = useQuery(catalogueMetaQuery);
  const { data: categories } = useQuery(categoriesQuery);
  const [duplicates, setDuplicates] = useState<string[] | null>(null);
  const [newCategory, setNewCategory] = useState<string | null>(null);
  const [barcodeDraft, setBarcodeDraft] = useState("");

  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: product ? toValues(product) : EMPTY,
  });
  const { errors } = form.formState;
  const units = useFieldArray({ control: form.control, name: "units" });

  const [mrp, price, controlled, baseUnit, barcodes, unitRows, priceUnit] = useWatch({
    control: form.control,
    name: ["mrp", "retail_price", "is_controlled", "base_unit", "barcodes", "units", "price_unit"],
  });
  const aboveMrp = mrp !== "" && price !== "" && Number(price) > Number(mrp);
  const unitChoices = priceUnitChoices(baseUnit, unitRows);
  const perUnit = unitChoices.find((u) => u.name === priceUnit) ?? autoPriceUnit(unitChoices);

  const save = useMutation({
    mutationFn: async ({ values, confirm }: { values: Values; confirm: boolean }) => {
      const body = toBody(values, confirm);
      if (product) {
        return unwrap(
          api.PATCH("/api/v1/products/{product_id}", {
            params: { path: { product_id: product.id } },
            body,
          }),
        );
      }
      return unwrap(api.POST("/api/v1/products", { body }));
    },
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["price-history", saved.id] });
      toast.success(product ? "Product saved" : "Product added", {
        description: `${saved.brand_name} ${saved.strength}${saved.is_active ? "" : " (inactive)"}`,
      });
      onDone();
    },
    onError: (error) => {
      if (!(error instanceof ApiError)) return toast.error("Could not save the product.");
      if (error.code === "possible_duplicate") {
        setDuplicates(error.details.map((d) => d.issue ?? ""));
        return;
      }
      let placed = false;
      for (const d of error.details) {
        const field = d.field as keyof Values | undefined;
        if (field && field in EMPTY) {
          form.setError(field, {
            message: d.issue === "above MRP" ? error.message : (d.issue ?? error.message),
          });
          placed = true;
        }
      }
      if (!placed) toast.error(error.message);
    },
  });

  const addCategory = useMutation({
    mutationFn: (name: string) => unwrap(api.POST("/api/v1/categories", { body: { name } })),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["categories"] });
      form.setValue("category_id", String(c.id), { shouldDirty: true });
      setNewCategory(null);
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not add category."),
  });

  const addBarcode = () => {
    const code = barcodeDraft.trim();
    if (!code) return;
    if (!/^[A-Za-z0-9-]{4,64}$/.test(code)) {
      form.setError("barcodes", { message: "4–64 letters, digits or dashes." });
      return;
    }
    if (!barcodes.includes(code)) {
      form.setValue("barcodes", [...barcodes, code], { shouldDirty: true });
    }
    form.clearErrors("barcodes");
    setBarcodeDraft("");
  };
  const onBarcodeKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" || e.key === ",") {
      e.preventDefault();
      addBarcode();
    }
  };

  const submit = (confirm: boolean) =>
    form.handleSubmit((values) => {
      setDuplicates(null);
      save.mutate({ values, confirm });
    })();

  return (
    <form
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        submit(false);
      }}
    >
      <fieldset disabled={!canEdit} className="space-y-7">
        <Section title="Identity">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Brand name" htmlFor="p-brand" error={errors.brand_name?.message}>
              <Input
                id="p-brand"
                {...form.register("brand_name")}
                aria-invalid={!!errors.brand_name}
              />
            </Field>
            <Field label="Generic name" htmlFor="p-generic" error={errors.generic_name?.message}>
              <Input
                id="p-generic"
                {...form.register("generic_name")}
                aria-invalid={!!errors.generic_name}
              />
            </Field>
            <Field label="Strength" htmlFor="p-strength" error={errors.strength?.message}>
              <Input
                id="p-strength"
                placeholder="500 mg"
                {...form.register("strength")}
                aria-invalid={!!errors.strength}
              />
            </Field>
            <Field label="Form" htmlFor="p-form" error={errors.dosage_form?.message}>
              <Select id="p-form" {...form.register("dosage_form")}>
                {meta?.dosage_forms.map((f) => (
                  <option key={f} value={f}>
                    {capitalise(f)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Pack size" htmlFor="p-pack" error={errors.pack_size?.message}>
              <Input
                id="p-pack"
                placeholder="10x10 tablets"
                {...form.register("pack_size")}
                aria-invalid={!!errors.pack_size}
              />
            </Field>
            <Field label="Manufacturer" htmlFor="p-mfr" error={errors.manufacturer?.message}>
              <Input id="p-mfr" {...form.register("manufacturer")} />
            </Field>
          </div>
          <Field label="Category" htmlFor="p-category">
            {newCategory === null ? (
              <Controller
                control={form.control}
                name="category_id"
                render={({ field }) => (
                  <Select
                    id="p-category"
                    value={field.value}
                    onChange={(e) =>
                      e.target.value === "__new__"
                        ? setNewCategory("")
                        : field.onChange(e.target.value)
                    }
                  >
                    <option value="">No category</option>
                    {categories?.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                    <option value="__new__">+ New category…</option>
                  </Select>
                )}
              />
            ) : (
              <div className="flex gap-2">
                <Input
                  id="p-category"
                  autoFocus
                  placeholder="e.g. Antibiotics"
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      if (newCategory.trim()) addCategory.mutate(newCategory.trim());
                    }
                  }}
                />
                <Button
                  variant="secondary"
                  loading={addCategory.isPending}
                  onClick={() => newCategory.trim() && addCategory.mutate(newCategory.trim())}
                >
                  Add
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  icon={X}
                  aria-label="Cancel"
                  onClick={() => setNewCategory(null)}
                />
              </div>
            )}
          </Field>
        </Section>

        <Section title="Units">
          <Field
            label="Smallest unit sold"
            htmlFor="p-base"
            error={errors.base_unit?.message}
            hint="Stock is counted in this unit, e.g. tablet, bottle, tube."
          >
            <Input id="p-base" {...form.register("base_unit")} aria-invalid={!!errors.base_unit} />
          </Field>
          <div className="space-y-2">
            <AnimatePresence initial={false}>
              {units.fields.map((f, i) => (
                <motion.div
                  key={f.id}
                  initial={{ opacity: 0, height: 0 }}
                  animate={{ opacity: 1, height: "auto" }}
                  exit={{ opacity: 0, height: 0 }}
                  className="overflow-hidden"
                >
                  <div className="flex items-start gap-2 pb-1">
                    <span className="mt-2.5 text-sm text-slate-500">1</span>
                    <div className="w-36">
                      <Input
                        placeholder="strip"
                        aria-label="Unit name"
                        {...form.register(`units.${i}.name`)}
                        aria-invalid={!!errors.units?.[i]?.name}
                      />
                    </div>
                    <span className="mt-2.5 text-sm text-slate-500">=</span>
                    <div className="w-24">
                      <Input
                        inputMode="numeric"
                        aria-label="How many base units"
                        {...form.register(`units.${i}.factor`)}
                        aria-invalid={!!errors.units?.[i]?.factor}
                      />
                    </div>
                    <span className="mt-2.5 text-sm text-slate-500">{baseUnit || "units"}</span>
                    <Button
                      variant="ghost"
                      size="icon"
                      icon={Trash2}
                      aria-label="Remove unit"
                      className="ml-auto"
                      onClick={() => units.remove(i)}
                    />
                  </div>
                </motion.div>
              ))}
            </AnimatePresence>
            <Button
              variant="ghost"
              size="sm"
              icon={Plus}
              onClick={() => units.append({ name: "", factor: "10" })}
            >
              Add larger unit (strip, box…)
            </Button>
          </div>
        </Section>

        <Section title="Pricing">
          {!canPrice && (
            <p className="glass-inset flex items-center gap-2 rounded-xl px-3 py-2 text-[13px] text-slate-600">
              <Info className="size-4 text-slate-400" />
              Your role can view prices but not change them. A pharmacist or owner sets prices.
            </p>
          )}
          <Field
            label="Prices are per"
            htmlFor="p-price-unit"
            error={errors.price_unit?.message}
            hint={
              perUnit && perUnit.factor > 1
                ? `Enter the price printed on one ${perUnit.name} (${perUnit.factor} ${baseUnit}). Smaller units are worked out at the counter.`
                : "Enter the price of one unit, as printed on the pack."
            }
          >
            <Select
              id="p-price-unit"
              className="max-w-60"
              disabled={!canPrice}
              {...form.register("price_unit")}
            >
              <option value="">Largest pack (automatic)</option>
              {unitChoices.map((u) => (
                <option key={u.name} value={u.name}>
                  {u.factor > 1 ? `${u.name} (${u.factor} ${baseUnit})` : u.name}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label={`MRP (Rs per ${perUnit?.name ?? "pack"})`}
              htmlFor="p-mrp"
              error={errors.mrp?.message}
              hint="Maximum retail price set by DRAP."
            >
              <Input
                id="p-mrp"
                inputMode="decimal"
                disabled={!canPrice}
                {...form.register("mrp")}
                aria-invalid={!!errors.mrp}
              />
            </Field>
            <Field
              label={`Retail price (Rs per ${perUnit?.name ?? "pack"})`}
              htmlFor="p-price"
              error={errors.retail_price?.message}
            >
              <Input
                id="p-price"
                inputMode="decimal"
                disabled={!canPrice}
                {...form.register("retail_price")}
                aria-invalid={!!errors.retail_price}
              />
            </Field>
          </div>
          <AnimatePresence>
            {aboveMrp && (
              <motion.p
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                className="flex items-center gap-2 rounded-xl border border-amber-200/80 bg-amber-50/80 px-3 py-2 text-[13px] text-amber-800"
              >
                <TriangleAlert className="size-4 shrink-0" />
                Retail price {formatPKR(price)} is above the MRP {formatPKR(mrp)}. Selling above MRP
                is against DRAP rules.
              </motion.p>
            )}
          </AnimatePresence>
        </Section>

        <Section title="Rules">
          <Field
            label="Reorder level"
            htmlFor="p-reorder"
            error={errors.reorder_level?.message}
            hint={`Warn when stock falls below this many ${baseUnit || "units"}.`}
          >
            <Input
              id="p-reorder"
              inputMode="numeric"
              className="max-w-40"
              {...form.register("reorder_level")}
            />
          </Field>
          <div className="space-y-2">
            <ToggleRow
              id="p-controlled"
              title="Controlled medicine"
              text="Narcotic or psychotropic: needs a prescription and pharmacist approval at the counter and online."
              control={form.control}
              name="is_controlled"
            />
            <ToggleRow
              id="p-rx"
              title="Prescription required"
              text={
                controlled
                  ? "Always on for controlled medicines."
                  : "Customers upload a prescription when ordering online."
              }
              control={form.control}
              name="requires_prescription"
              forcedOn={controlled}
            />
            <ToggleRow
              id="p-active"
              title="Available for sale"
              text="Inactive products stay in the catalogue but cannot be sold."
              control={form.control}
              name="is_active"
              error={errors.is_active?.message}
            />
          </div>
        </Section>

        <Section title="Barcodes">
          <div className="flex flex-wrap gap-1.5">
            <AnimatePresence initial={false}>
              {barcodes.map((code) => (
                <motion.span
                  key={code}
                  layout
                  initial={{ opacity: 0, scale: 0.9 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.9 }}
                  className="glass-inset inline-flex items-center gap-1.5 rounded-lg py-1 pl-2.5 pr-1 font-mono text-[12.5px] text-slate-700"
                >
                  {code}
                  <button
                    type="button"
                    aria-label={`Remove barcode ${code}`}
                    onClick={() =>
                      form.setValue(
                        "barcodes",
                        barcodes.filter((b) => b !== code),
                        { shouldDirty: true },
                      )
                    }
                    className="grid size-5 place-items-center rounded text-slate-400 hover:bg-white hover:text-slate-700"
                  >
                    <X className="size-3" />
                  </button>
                </motion.span>
              ))}
            </AnimatePresence>
          </div>
          <Field
            label="Add barcode"
            htmlFor="p-barcode"
            error={errors.barcodes?.message}
            hint="Scan or type, then press Enter."
          >
            <Input
              id="p-barcode"
              icon={Barcode}
              value={barcodeDraft}
              onChange={(e) => setBarcodeDraft(e.target.value)}
              onKeyDown={onBarcodeKey}
              onBlur={addBarcode}
            />
          </Field>
        </Section>
      </fieldset>

      <AnimatePresence>
        {duplicates && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            className="mt-6 rounded-xl border border-amber-200/80 bg-amber-50/80 p-4 text-[13px] text-amber-900"
            role="alert"
          >
            <p className="flex items-center gap-2 font-medium">
              <CircleAlert className="size-4" /> This looks like a product you already have:
            </p>
            <ul className="ml-6 mt-1.5 list-disc space-y-0.5">
              {duplicates.map((d) => (
                <li key={d}>{d}</li>
              ))}
            </ul>
            <div className="mt-3 flex gap-2">
              <Button size="sm" variant="secondary" onClick={() => setDuplicates(null)}>
                Go back
              </Button>
              <Button size="sm" loading={save.isPending} onClick={() => submit(true)}>
                It's different, save anyway
              </Button>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {canEdit && (
        <div className="sticky bottom-0 -mx-6 -mb-5 mt-6 flex justify-end gap-2 border-t border-slate-900/[0.06] bg-white/60 px-6 py-4 backdrop-blur-md">
          <Button variant="ghost" onClick={onDone}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending && !duplicates}>
            {product ? "Save changes" : "Add product"}
          </Button>
        </div>
      )}
    </form>
  );
}

type ToggleName = "is_controlled" | "requires_prescription" | "is_active";

function ToggleRow({
  id,
  title,
  text,
  control,
  name,
  forcedOn,
  error,
}: {
  id: string;
  title: string;
  text: string;
  control: Control<Values>;
  name: ToggleName;
  forcedOn?: boolean;
  error?: string | undefined;
}) {
  return (
    <div className="glass-inset rounded-xl px-4 py-3">
      <div className="flex items-center justify-between gap-4">
        <div>
          <label htmlFor={id} className="text-sm font-medium text-slate-800">
            {title}
          </label>
          <p className="text-[12.5px] text-slate-500">{text}</p>
        </div>
        <Controller
          control={control}
          name={name}
          render={({ field }) => (
            <Switch
              id={id}
              checked={forcedOn || field.value}
              onCheckedChange={field.onChange}
              disabled={forcedOn}
            />
          )}
        />
      </div>
      {error && (
        <p role="alert" className="mt-2 flex items-center gap-1.5 text-[12.5px] text-rose-600">
          <CircleAlert className="size-3.5" />
          {error}
        </p>
      )}
    </div>
  );
}

const infoSchema = z.object({
  general_use: z
    .string()
    .trim()
    .min(1, "Describe what the medicine is generally used for.")
    .max(2000),
  storage: z.string().trim().max(1000),
  warnings: z.string().trim().max(2000),
});
type InfoValues = z.infer<typeof infoSchema>;

function InfoPanel({ product }: { product: ProductOut }) {
  const qc = useQueryClient();
  const { can } = useSession();
  const key = ["product-info", product.id];
  const { data: info, isLoading } = useQuery({
    queryKey: key,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products/{product_id}/info", {
          params: { path: { product_id: product.id } },
        }),
      ),
  });
  const form = useForm<InfoValues>({ resolver: zodResolver(infoSchema) });
  const { errors, isDirty } = form.formState;

  useEffect(() => {
    form.reset({
      general_use: info?.general_use ?? "",
      storage: info?.storage ?? "",
      warnings: info?.warnings ?? "",
    });
  }, [info, form]);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: key });
    qc.invalidateQueries({ queryKey: ["products"] });
  };
  const save = useMutation({
    mutationFn: (v: InfoValues) =>
      unwrap(
        api.PUT("/api/v1/products/{product_id}/info", {
          params: { path: { product_id: product.id } },
          body: {
            general_use: v.general_use,
            storage: v.storage || null,
            warnings: v.warnings || null,
          },
        }),
      ),
    onSuccess: () => {
      refresh();
      toast.success("Information saved", {
        description: "A pharmacist must verify it before customers see it.",
      });
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not save."),
  });
  const verify = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/products/{product_id}/info/verify", {
          params: { path: { product_id: product.id } },
        }),
      ),
    onSuccess: () => {
      refresh();
      toast.success("Verified", {
        description: "This information can now appear in the store and chatbot.",
      });
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not verify."),
  });

  if (isLoading) return null;
  const canEdit = can("catalogue.edit");

  return (
    <form className="space-y-4" noValidate onSubmit={form.handleSubmit((v) => save.mutate(v))}>
      {info ? (
        info.verified ? (
          <p className="flex items-center gap-2 rounded-xl border border-emerald-200/80 bg-emerald-50/80 px-3 py-2.5 text-[13px] text-emerald-800">
            <BadgeCheck className="size-4 shrink-0" />
            Verified by {info.verified_by} on {formatDateTime(info.verified_at)}. Shown to
            customers.
          </p>
        ) : (
          <p className="flex items-center gap-2 rounded-xl border border-amber-200/80 bg-amber-50/80 px-3 py-2.5 text-[13px] text-amber-800">
            <CircleAlert className="size-4 shrink-0" />
            Not yet verified. Customers and the chatbot will not see it until a pharmacist verifies
            it.
          </p>
        )
      ) : (
        <p className="glass-inset flex items-center gap-2 rounded-xl px-3 py-2.5 text-[13px] text-slate-600">
          <Info className="size-4 shrink-0 text-slate-400" />
          General information only — no personal dosing advice (SRS 4.9).
        </p>
      )}
      <fieldset disabled={!canEdit} className="space-y-4">
        <Field label="General use" htmlFor="i-use" error={errors.general_use?.message}>
          <Textarea
            id="i-use"
            rows={4}
            {...form.register("general_use")}
            aria-invalid={!!errors.general_use}
          />
        </Field>
        <Field label="Storage" htmlFor="i-storage" error={errors.storage?.message}>
          <Textarea id="i-storage" rows={2} {...form.register("storage")} />
        </Field>
        <Field label="Warnings" htmlFor="i-warnings" error={errors.warnings?.message}>
          <Textarea id="i-warnings" rows={3} {...form.register("warnings")} />
        </Field>
      </fieldset>
      <div className="flex justify-end gap-2 pt-1">
        {info && !info.verified && !isDirty && can("catalogue.verify_info") && (
          <Button
            variant="secondary"
            icon={BadgeCheck}
            loading={verify.isPending}
            onClick={() => verify.mutate()}
          >
            Verify information
          </Button>
        )}
        {canEdit && (
          <Button type="submit" loading={save.isPending} disabled={!isDirty}>
            Save information
          </Button>
        )}
      </div>
    </form>
  );
}

function PriceHistory({ productId }: { productId: number }) {
  const { data, isLoading } = useQuery({
    queryKey: ["price-history", productId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products/{product_id}/price-history", {
          params: { path: { product_id: productId } },
        }),
      ),
  });
  if (isLoading) return null;
  if (!data?.length) return <EmptyState icon={History} title="No price changes yet" />;
  return (
    <ol className="relative space-y-3 border-l border-slate-900/[0.08] pl-5">
      {data.map((c, i) => (
        <motion.li
          key={`${c.changed_at}-${c.field}`}
          initial={{ opacity: 0, x: -6 }}
          animate={{ opacity: 1, x: 0 }}
          transition={{ delay: i * 0.03 }}
          className="relative"
        >
          <span className="absolute -left-[25px] top-1.5 size-2.5 rounded-full border-2 border-white bg-brand-500" />
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={c.field === "mrp" ? "info" : "brand"}>
              {c.field === "mrp" ? "MRP" : "Retail price"}
            </Badge>
            <span className="tabular-nums text-slate-500">{formatPKR(c.old_value)}</span>
            <ArrowRight className="size-3.5 text-slate-400" />
            <span className="font-medium tabular-nums text-slate-900">
              {formatPKR(c.new_value)}
            </span>
          </div>
          <p className="mt-0.5 text-[12.5px] text-slate-500">
            {formatDateTime(c.changed_at)}
            {c.changed_by && ` · ${c.changed_by}`}
          </p>
        </motion.li>
      ))}
    </ol>
  );
}
