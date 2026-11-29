import { cn } from "@pharmnetix/ui";
import { Maximize2, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useRef, useState, type PointerEvent } from "react";
import { pageImageUrl } from "@/lib/invoices";

/** The original photo beside the table (REQ-IVP-10): wheel/buttons zoom, drag to pan. */
export function ImageViewer({ invoiceId, pages }: { invoiceId: number; pages: number[] }) {
  const [page, setPage] = useState(pages[0] ?? 1);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null);

  const clamp = (z: number) => Math.min(5, Math.max(1, z));
  const reset = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  };
  // React registers wheel handlers as passive, so preventDefault() would not stop the page from
  // scrolling. Attach a non-passive listener to zoom the photo instead.
  const area = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = area.current;
    if (!el) return;
    const onWheel = (e: globalThis.WheelEvent) => {
      e.preventDefault();
      setZoom((z) => Math.min(5, Math.max(1, z * (e.deltaY < 0 ? 1.15 : 1 / 1.15))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);
  const onDown = (e: PointerEvent) => {
    (e.target as Element).setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y };
  };
  const onMove = (e: PointerEvent) => {
    if (!drag.current) return;
    setPan({
      x: drag.current.px + (e.clientX - drag.current.x),
      y: drag.current.py + (e.clientY - drag.current.y),
    });
  };

  return (
    <div className="glass flex h-full flex-col overflow-hidden rounded-glass">
      <div className="flex items-center justify-between gap-2 border-b border-slate-900/[0.06] px-3 py-2">
        <div className="flex gap-1">
          {pages.map((p) => (
            <button
              key={p}
              onClick={() => {
                setPage(p);
                reset();
              }}
              className={cn(
                "h-7 rounded-lg px-2.5 text-[12.5px] font-medium transition-colors",
                p === page
                  ? "bg-white/90 text-slate-900 shadow-sm"
                  : "text-slate-500 hover:bg-white/60",
              )}
            >
              Page {p}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1 text-slate-500">
          <button
            aria-label="Zoom out"
            onClick={() => setZoom((z) => clamp(z / 1.3))}
            className="grid size-7 place-items-center rounded-lg hover:bg-white/70"
          >
            <ZoomOut className="size-4" />
          </button>
          <span className="w-10 text-center text-[12px] tabular-nums">
            {Math.round(zoom * 100)}%
          </span>
          <button
            aria-label="Zoom in"
            onClick={() => setZoom((z) => clamp(z * 1.3))}
            className="grid size-7 place-items-center rounded-lg hover:bg-white/70"
          >
            <ZoomIn className="size-4" />
          </button>
          <button
            aria-label="Fit"
            onClick={reset}
            className="grid size-7 place-items-center rounded-lg hover:bg-white/70"
          >
            <Maximize2 className="size-4" />
          </button>
        </div>
      </div>
      <div
        className="relative min-h-[420px] flex-1 cursor-grab touch-none overflow-hidden bg-slate-900/[0.04] active:cursor-grabbing"
        ref={area}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={() => (drag.current = null)}
        onDoubleClick={() => setZoom((z) => (z > 1 ? 1 : 2.2))}
      >
        <img
          src={pageImageUrl(invoiceId, page)}
          alt={`Invoice page ${page}`}
          draggable={false}
          className="absolute inset-0 h-full w-full select-none object-contain transition-transform duration-75"
          style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})` }}
        />
      </div>
    </div>
  );
}
