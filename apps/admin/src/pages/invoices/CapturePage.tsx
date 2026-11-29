import { ApiError } from "@pharmnetix/api-client";
import { Button, GlassCard, PageHeader, toast } from "@pharmnetix/ui";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Aperture,
  Camera,
  ImagePlus,
  Layers,
  Lightbulb,
  ScanLine,
  SwitchCamera,
  Trash2,
  Upload,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { uploadInvoice } from "@/lib/invoices";

type Shot = { id: string; blob: Blob; url: string; longSide?: number };
const MAX_PAGES = 10;
/** Below this the small batch/expiry print is ~12 px tall and OCR misreads letters (6J051 -> 63051). */
const MIN_LONG_SIDE = 2000;

async function longSide(blob: Blob): Promise<number | undefined> {
  try {
    const bmp = await createImageBitmap(blob);
    const side = Math.max(bmp.width, bmp.height);
    bmp.close();
    return side;
  } catch {
    return undefined;
  }
}

/**
 * One capture screen for every camera (REQ-IVP-01, PNX-051): a phone's rear camera, a counter
 * webcam, or an existing photo. Live camera needs HTTPS (or localhost); the file picker always
 * works and on phones opens the native camera app.
 */
export function CapturePage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const video = useRef<HTMLVideoElement>(null);
  const stream = useRef<MediaStream | null>(null);
  const [facing, setFacing] = useState<"environment" | "user">("environment");
  // No camera API at all (e.g. plain http on a phone): known up front, no effect needed.
  const cameraSupported =
    typeof navigator !== "undefined" && !!navigator.mediaDevices?.getUserMedia;
  const [cameraError, setCameraError] = useState<string | null>(
    cameraSupported
      ? null
      : "This browser cannot open the camera here. Use “Choose photos” instead.",
  );
  const [shots, setShots] = useState<Shot[]>([]);
  const [flash, setFlash] = useState(false);

  const stop = () => {
    stream.current?.getTracks().forEach((t) => t.stop());
    stream.current = null;
  };

  useEffect(() => {
    if (!cameraSupported) return;
    let cancelled = false;
    navigator.mediaDevices
      .getUserMedia({
        video: { facingMode: facing, width: { ideal: 2560 }, height: { ideal: 1920 } },
        audio: false,
      })
      .then((s) => {
        if (cancelled) return s.getTracks().forEach((t) => t.stop());
        stop();
        stream.current = s;
        if (video.current) video.current.srcObject = s;
        setCameraError(null);
      })
      .catch(() =>
        setCameraError(
          "No camera access. Allow the camera in the browser, or use “Choose photos”. (On a phone, the camera needs the secure https address.)",
        ),
      );
    return () => {
      cancelled = true;
      stop();
    };
  }, [facing, cameraSupported]);

  // Release thumbnail memory when leaving the screen (removed pages are released on removal).
  const shotsRef = useRef<Shot[]>([]);
  useEffect(() => {
    shotsRef.current = shots;
  }, [shots]);
  useEffect(() => () => shotsRef.current.forEach((s) => URL.revokeObjectURL(s.url)), []);

  const add = useCallback((blob: Blob) => {
    const id = crypto.randomUUID();
    setShots((prev) =>
      prev.length >= MAX_PAGES ? prev : [...prev, { id, blob, url: URL.createObjectURL(blob) }],
    );
    void longSide(blob).then((side) => {
      setShots((prev) => prev.map((s) => (s.id === id ? { ...s, longSide: side } : s)));
      if (side && side < MIN_LONG_SIDE) {
        toast.warning("This photo is small, so some text may be misread", {
          description: `${side} px on the long side; ${MIN_LONG_SIDE}+ reads best. Take it with the camera here, or send the original photo (WhatsApp: attach as Document).`,
          duration: 9000,
        });
      }
    });
  }, []);

  const snap = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = v.videoWidth;
    canvas.height = v.videoHeight;
    canvas.getContext("2d")?.drawImage(v, 0, 0);
    setFlash(true);
    setTimeout(() => setFlash(false), 180);
    canvas.toBlob((b) => b && add(b), "image/jpeg", 0.92);
  };

  const upload = useMutation({
    mutationFn: () => uploadInvoice(shots.map((s) => s.blob)),
    onSuccess: (inv) => {
      qc.invalidateQueries({ queryKey: ["invoices"] });
      toast.success("Invoice uploaded", {
        description: "Reading it now. You can check it in a moment.",
      });
      navigate(`/invoices/${inv.id}`, { replace: true });
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Upload failed."),
  });

  return (
    <>
      <PageHeader
        icon={ScanLine}
        title="Capture invoice"
        description="Photograph every page of the supplier's invoice, in order."
      />
      <div className="grid gap-5 lg:grid-cols-[1fr_20rem]">
        <GlassCard className="overflow-hidden p-3">
          <div className="relative aspect-[3/4] w-full overflow-hidden rounded-2xl bg-slate-900 sm:aspect-[4/3]">
            {cameraError ? (
              <div className="grid h-full place-items-center p-8 text-center text-sm text-slate-300">
                <div>
                  <Camera className="mx-auto mb-3 size-8 text-slate-500" />
                  {cameraError}
                </div>
              </div>
            ) : (
              <>
                <video
                  ref={video}
                  autoPlay
                  playsInline
                  muted
                  className="h-full w-full object-cover"
                />
                {/* Framing guide: corner brackets show where the page should sit. */}
                <div className="pointer-events-none absolute inset-[7%]">
                  {[
                    "left-0 top-0 border-l-2 border-t-2",
                    "right-0 top-0 border-r-2 border-t-2",
                    "bottom-0 left-0 border-b-2 border-l-2",
                    "bottom-0 right-0 border-b-2 border-r-2",
                  ].map((c) => (
                    <span key={c} className={`absolute size-10 rounded-sm border-white/85 ${c}`} />
                  ))}
                  <motion.div
                    className="absolute inset-x-0 h-0.5 bg-gradient-to-r from-transparent via-brand-300/80 to-transparent"
                    animate={{ top: ["8%", "92%", "8%"] }}
                    transition={{ duration: 3.6, repeat: Infinity, ease: "easeInOut" }}
                  />
                </div>
                <AnimatePresence>
                  {flash && (
                    <motion.div
                      className="absolute inset-0 bg-white"
                      initial={{ opacity: 0.85 }}
                      animate={{ opacity: 0 }}
                      exit={{ opacity: 0 }}
                      transition={{ duration: 0.18 }}
                    />
                  )}
                </AnimatePresence>
              </>
            )}
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-center gap-3">
            <label className="glass-inset inline-flex h-10 cursor-pointer items-center gap-2 rounded-xl px-4 text-sm font-medium text-slate-700 hover:bg-white/85">
              <ImagePlus className="size-4" />
              Choose photos
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                capture="environment"
                multiple
                className="hidden"
                onChange={(e) => {
                  Array.from(e.target.files ?? []).forEach(add);
                  e.target.value = "";
                }}
              />
            </label>
            <motion.button
              whileTap={{ scale: 0.92 }}
              onClick={snap}
              disabled={!!cameraError || shots.length >= MAX_PAGES}
              aria-label="Take photo"
              className="grid size-16 place-items-center rounded-full bg-white shadow-[0_10px_30px_-10px_rgb(15_23_42/0.5)] ring-4 ring-brand-500/40 transition disabled:opacity-40"
            >
              <Aperture className="size-7 text-brand-700" />
            </motion.button>
            <Button
              variant="secondary"
              icon={SwitchCamera}
              disabled={!!cameraError}
              onClick={() => setFacing((f) => (f === "environment" ? "user" : "environment"))}
            >
              Switch
            </Button>
          </div>
        </GlassCard>

        <div className="space-y-4">
          <GlassCard className="p-4">
            <div className="mb-3 flex items-center justify-between">
              <p className="flex items-center gap-2 text-sm font-medium text-slate-900">
                <Layers className="size-4 text-brand-600" /> Pages ({shots.length}/{MAX_PAGES})
              </p>
            </div>
            {shots.length === 0 ? (
              <p className="text-[13px] text-slate-500">No pages yet. Take a photo of page 1.</p>
            ) : (
              <motion.ol layout className="grid grid-cols-3 gap-2">
                <AnimatePresence>
                  {shots.map((s, i) => (
                    <motion.li
                      key={s.id}
                      layout
                      initial={{ opacity: 0, scale: 0.85 }}
                      animate={{ opacity: 1, scale: 1 }}
                      exit={{ opacity: 0, scale: 0.85 }}
                      className="group relative aspect-[3/4] overflow-hidden rounded-xl ring-1 ring-slate-900/10"
                    >
                      <img
                        src={s.url}
                        alt={`Page ${i + 1}`}
                        className="h-full w-full object-cover"
                      />
                      <span className="absolute left-1 top-1 rounded-md bg-slate-900/70 px-1.5 text-[11px] font-medium text-white">
                        {i + 1}
                      </span>
                      {s.longSide !== undefined && s.longSide < MIN_LONG_SIDE && (
                        <span className="absolute inset-x-1 bottom-1 rounded-md bg-amber-500/90 px-1 text-center text-[10px] font-medium text-white">
                          Low resolution
                        </span>
                      )}
                      <button
                        onClick={() => {
                          URL.revokeObjectURL(s.url);
                          setShots((prev) => prev.filter((x) => x.id !== s.id));
                        }}
                        aria-label={`Remove page ${i + 1}`}
                        className="absolute right-1 top-1 grid size-6 place-items-center rounded-md bg-slate-900/70 text-white opacity-0 transition group-hover:opacity-100 focus:opacity-100"
                      >
                        <Trash2 className="size-3.5" />
                      </button>
                    </motion.li>
                  ))}
                </AnimatePresence>
              </motion.ol>
            )}
            <Button
              className="mt-4 w-full"
              icon={Upload}
              disabled={!shots.length}
              loading={upload.isPending}
              onClick={() => upload.mutate()}
            >
              Upload {shots.length > 1 ? `${shots.length} pages` : "invoice"}
            </Button>
          </GlassCard>

          <GlassCard className="p-4">
            <p className="mb-2 flex items-center gap-2 text-sm font-medium text-slate-900">
              <Lightbulb className="size-4 text-amber-500" /> For the best reading
            </p>
            <ul className="space-y-1.5 text-[13px] text-slate-600">
              <li>• Put the invoice on a plain, dark surface.</li>
              <li>• Fit the whole page inside the corners.</li>
              <li>• Hold the phone flat above the page; avoid glare.</li>
              <li>• Use the camera here, not a forwarded WhatsApp photo (it shrinks the image).</li>
              <li>• Ticks or circles over the quantity are fine: it is worked out and flagged.</li>
            </ul>
          </GlassCard>
        </div>
      </div>
    </>
  );
}
