import { ApiError, toApiError } from "@pharmnetix/api-client";
import { Badge, Button, Dialog, toast } from "@pharmnetix/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  CircleCheck,
  CircleX,
  Download,
  FileSpreadsheet,
  FolderPlus,
  UploadCloud,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useRef, useState, type DragEvent } from "react";
import type { ImportReport } from "@/lib/api";
import { templateCsv } from "@/lib/catalogue";

/** multipart upload; the typed client is JSON-oriented, so this one call uses fetch directly. */
async function upload(file: File, dryRun: boolean): Promise<ImportReport> {
  const body = new FormData();
  body.append("file", file);
  let res: Response;
  try {
    res = await fetch(`/api/v1/products/import?dry_run=${dryRun}`, {
      method: "POST",
      body,
      credentials: "include",
    });
  } catch {
    throw new ApiError(0, "network_error", "Could not reach the server. Please try again.");
  }
  const json: unknown = await res.json().catch(() => null);
  if (!res.ok) throw toApiError(res.status, json);
  return json as ImportReport;
}

function downloadTemplate() {
  const url = URL.createObjectURL(new Blob([templateCsv()], { type: "text/csv" }));
  const a = Object.assign(document.createElement("a"), {
    href: url,
    download: "pharmnetix-products-template.csv",
  });
  a.click();
  URL.revokeObjectURL(url);
}

export function ImportDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [dragging, setDragging] = useState(false);

  const check = useMutation({
    mutationFn: (f: File) => upload(f, true),
    onSuccess: setReport,
    onError: (e) => {
      setReport(null);
      toast.error(e instanceof ApiError ? e.message : "Could not read the file.", {
        description:
          e instanceof ApiError ? e.details.map((d) => d.issue).join(", ") || undefined : undefined,
      });
    },
  });
  const run = useMutation({
    mutationFn: (f: File) => upload(f, false),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["categories"] });
      toast.success(`${r.created} products imported`, {
        description: r.errors.length
          ? `${r.total_rows - r.valid_rows} rows were skipped.`
          : undefined,
      });
      close();
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Import failed."),
  });

  const pick = (f: File | undefined) => {
    if (!f) return;
    setFile(f);
    check.mutate(f);
  };
  const close = () => {
    setFile(null);
    setReport(null);
    onClose();
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files[0]);
  };

  const rejected = report ? report.total_rows - report.valid_rows : 0;

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && close()}
      title="Import products from CSV"
      description="We check every row first. Valid rows are imported; problem rows are listed and skipped."
      className="max-w-2xl"
      footer={
        <>
          <Button variant="ghost" onClick={close}>
            Cancel
          </Button>
          <Button
            disabled={!report || report.valid_rows === 0}
            loading={run.isPending}
            onClick={() => file && run.mutate(file)}
          >
            {report ? `Import ${report.valid_rows} products` : "Import"}
          </Button>
        </>
      }
    >
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        onClick={() => input.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-8 text-center transition-colors ${
          dragging
            ? "border-brand-400 bg-brand-50/60"
            : "border-slate-300/70 bg-white/40 hover:border-brand-300"
        }`}
      >
        {file ? (
          <FileSpreadsheet className="mb-2 size-7 text-brand-600" strokeWidth={1.6} />
        ) : (
          <UploadCloud className="mb-2 size-7 text-slate-400" strokeWidth={1.6} />
        )}
        <p className="text-sm font-medium text-slate-800">
          {file ? file.name : "Drop a CSV file here, or click to choose"}
        </p>
        <p className="mt-0.5 text-[12.5px] text-slate-500">UTF-8 CSV, up to 5,000 rows and 2 MB.</p>
        <input
          ref={input}
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      <button
        type="button"
        onClick={downloadTemplate}
        className="mt-2 inline-flex items-center gap-1.5 text-[13px] font-medium text-brand-700 hover:text-brand-800"
      >
        <Download className="size-3.5" /> Download the template
      </button>

      <AnimatePresence mode="wait">
        {check.isPending && (
          <motion.p
            key="checking"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="mt-4 text-sm text-slate-500"
          >
            Checking every row…
          </motion.p>
        )}
        {report && !check.isPending && (
          <motion.div
            key="report"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            className="mt-5 space-y-3"
          >
            <div className="grid grid-cols-3 gap-2">
              <Stat label="Rows" value={report.total_rows} />
              <Stat label="Ready to import" value={report.valid_rows} tone="good" />
              <Stat label="Will be skipped" value={rejected} tone={rejected ? "bad" : undefined} />
            </div>
            {report.categories_created.length > 0 && (
              <p className="flex flex-wrap items-center gap-1.5 text-[13px] text-slate-600">
                <FolderPlus className="size-4 text-slate-400" /> New categories:
                {report.categories_created.map((c) => (
                  <Badge key={c} tone="brand">
                    {c}
                  </Badge>
                ))}
              </p>
            )}
            {report.errors.length > 0 && (
              <div className="max-h-56 overflow-y-auto rounded-xl border border-rose-200/70 bg-rose-50/50">
                <table className="w-full text-[13px]">
                  <thead className="sticky top-0 bg-rose-50/95 text-left text-[11.5px] uppercase tracking-wide text-rose-700/80">
                    <tr>
                      <th className="px-3 py-2 font-medium">Row</th>
                      <th className="px-3 py-2 font-medium">Column</th>
                      <th className="px-3 py-2 font-medium">Problem</th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.errors.map((e, i) => (
                      <tr key={i} className="border-t border-rose-200/50 text-rose-900">
                        <td className="px-3 py-1.5 tabular-nums">{e.row}</td>
                        <td className="px-3 py-1.5 font-mono text-[12px]">{e.field}</td>
                        <td className="px-3 py-1.5">{e.issue}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </Dialog>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: "good" | "bad" | undefined;
}) {
  const Icon = tone === "good" ? CircleCheck : tone === "bad" ? CircleX : null;
  return (
    <div className="glass-inset rounded-xl px-3 py-2.5">
      <p className="text-[12px] text-slate-500">{label}</p>
      <p
        className={`mt-0.5 flex items-center gap-1.5 text-lg font-semibold tabular-nums ${
          tone === "good" ? "text-emerald-700" : tone === "bad" ? "text-rose-700" : "text-slate-900"
        }`}
      >
        {Icon && <Icon className="size-4" />}
        {value.toLocaleString()}
      </p>
    </div>
  );
}
