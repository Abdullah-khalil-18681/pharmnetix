import { Backdrop, Button, GlassCard } from "@pharmnetix/ui";
import { ArrowLeft, Compass, ShieldOff, type LucideIcon } from "lucide-react";
import { motion } from "motion/react";
import { useNavigate } from "react-router";

function StatusCard({
  icon: Icon,
  title,
  text,
}: {
  icon: LucideIcon;
  title: string;
  text: string;
}) {
  const navigate = useNavigate();
  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      className="mx-auto mt-16 max-w-md"
    >
      <GlassCard className="p-8 text-center">
        <div className="glass-inset mx-auto mb-4 grid size-12 place-items-center rounded-2xl text-slate-500">
          <Icon className="size-5" strokeWidth={1.8} />
        </div>
        <h1 className="text-lg font-semibold text-slate-900">{title}</h1>
        <p className="mt-1.5 text-sm text-slate-500">{text}</p>
        <Button variant="secondary" icon={ArrowLeft} className="mt-6" onClick={() => navigate("/")}>
          Back to dashboard
        </Button>
      </GlassCard>
    </motion.div>
  );
}

export function ForbiddenPage() {
  return (
    <StatusCard
      icon={ShieldOff}
      title="You don't have access to this page"
      text="Ask the pharmacy owner to grant your role the permission if you need it."
    />
  );
}

export function NotFoundPage() {
  return (
    <div className="min-h-dvh px-4">
      <Backdrop />
      <StatusCard
        icon={Compass}
        title="Page not found"
        text="The link may be old, or the page may have moved."
      />
    </div>
  );
}
