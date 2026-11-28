import { Backdrop } from "@pharmnetix/ui";
import { LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";
import { ForbiddenPage } from "@/pages/StatusPages";
import { useSession } from "./context";

export function FullScreenLoader() {
  return (
    <div className="grid min-h-dvh place-items-center">
      <Backdrop />
      <LoaderCircle className="size-6 animate-spin text-brand-600" aria-label="Loading" />
    </div>
  );
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const { me } = useSession();
  const location = useLocation();
  if (me === undefined) return <FullScreenLoader />;
  if (me === null) {
    return <Navigate to="/login" replace state={{ from: location.pathname, expired: true }} />;
  }
  return children;
}

/** UI guard only; the API enforces the same permission on every request. */
export function RequirePermission({
  permission,
  children,
}: {
  permission: string;
  children: ReactNode;
}) {
  const { can } = useSession();
  return can(permission) ? children : <ForbiddenPage />;
}
