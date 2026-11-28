import { ApiError, unwrap } from "@pharmnetix/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, type ReactNode } from "react";
import { api, sessionEvents, type Me } from "@/lib/api";
import { SessionContext, type Session } from "./context";

const ME_KEY = ["me"] as const;

async function fetchMe(): Promise<Me | null> {
  try {
    return await unwrap(api.GET("/api/v1/auth/me"));
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const { data: me } = useQuery({ queryKey: ME_KEY, queryFn: fetchMe, staleTime: Infinity });

  // Any 401 from the API means the session is gone: drop cached data and show sign-in.
  useEffect(() => {
    const onExpired = () => {
      if (qc.getQueryData(ME_KEY)) {
        qc.clear();
        qc.setQueryData(ME_KEY, null);
      }
    };
    sessionEvents.addEventListener("expired", onExpired);
    return () => sessionEvents.removeEventListener("expired", onExpired);
  }, [qc]);

  const login = useMutation({
    mutationFn: (body: { username: string; password: string }) =>
      unwrap(api.POST("/api/v1/auth/login", { body })),
    onSuccess: (user) => qc.setQueryData(ME_KEY, user),
  });

  const value = useMemo<Session>(() => {
    const granted = new Set(me?.permissions ?? []);
    return {
      me,
      can: (permission) => granted.has(permission),
      signIn: (username, password) => login.mutateAsync({ username, password }),
      signOut: async () => {
        try {
          await unwrap(api.POST("/api/v1/auth/logout"));
        } finally {
          qc.clear();
          qc.setQueryData(ME_KEY, null);
        }
      },
      signingIn: login.isPending,
    };
  }, [me, login, qc]);

  return <SessionContext value={value}>{children}</SessionContext>;
}
