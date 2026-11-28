import { createContext, use } from "react";
import type { Me } from "@/lib/api";

export type Session = {
  /** undefined while the first check is in flight, null when signed out. */
  me: Me | null | undefined;
  can: (permission: string) => boolean;
  signIn: (username: string, password: string) => Promise<Me>;
  signOut: () => Promise<void>;
  signingIn: boolean;
};

export const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const ctx = use(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside <SessionProvider>");
  return ctx;
}

/** The signed-in user. Only call below <RequireAuth>, where `me` is guaranteed. */
export function useMe(): Me {
  const { me } = useSession();
  if (!me) throw new Error("useMe called without a signed-in user");
  return me;
}
