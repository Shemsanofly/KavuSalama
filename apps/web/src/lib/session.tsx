"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef } from "react";

import { api, ApiError, NetworkError } from "@/lib/api/client";
import type { User } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { clearUserData, loadSessionUser, saveSessionUser } from "@/lib/offline/db";

type SessionState = {
  user: User | null;
  /** True when the profile comes from this device because the API is unreachable. */
  offline: boolean;
};

interface SessionContextValue {
  user: User | null;
  status: "loading" | "authenticated" | "unauthenticated";
  offline: boolean;
  setUser: (user: User) => void;
  logout: () => Promise<void>;
  refresh: () => void;
}

const SessionContext = createContext<SessionContextValue | null>(null);
export const SESSION_KEY = ["session"] as const;

async function loadSession(): Promise<SessionState> {
  try {
    const user = await api.get<User>("/auth/me");
    void saveSessionUser(user);
    return { user, offline: false };
  } catch (err) {
    if (err instanceof NetworkError) {
      const cached = await loadSessionUser();
      if (cached) return { user: cached, offline: true };
    }
    if (err instanceof ApiError && err.status === 401) {
      void saveSessionUser(null);
      return { user: null, offline: false };
    }
    throw err;
  }
}

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient();
  const router = useRouter();
  const { setLang } = useI18n();
  const query = useQuery({
    queryKey: SESSION_KEY,
    queryFn: loadSession,
    staleTime: 5 * 60_000,
    retry: false,
    refetchOnWindowFocus: true,
  });
  const langAppliedFor = useRef<string | null>(null);
  const user = query.data?.user ?? null;

  useEffect(() => {
    if (user && langAppliedFor.current !== user.id) {
      langAppliedFor.current = user.id;
      setLang(user.preferred_language);
    }
  }, [user, setLang]);

  const setUser = useCallback(
    (u: User) => {
      qc.setQueryData<SessionState>(SESSION_KEY, { user: u, offline: false });
      void saveSessionUser(u);
    },
    [qc],
  );

  const logout = useCallback(async () => {
    const current = qc.getQueryData<SessionState>(SESSION_KEY)?.user;
    try {
      await api.post("/auth/logout");
    } catch {
      /* offline: cookies are cleared server-side on next request anyway */
    }
    if (current) await clearUserData(current.id);
    await saveSessionUser(null);
    langAppliedFor.current = null;
    qc.clear();
    qc.setQueryData<SessionState>(SESSION_KEY, { user: null, offline: false });
    router.replace("/login");
  }, [qc, router]);

  const value = useMemo<SessionContextValue>(
    () => ({
      user,
      status: query.isPending ? "loading" : user ? "authenticated" : "unauthenticated",
      offline: query.data?.offline ?? false,
      setUser,
      logout,
      refresh: () => void query.refetch(),
    }),
    [user, query, setUser, logout],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): SessionContextValue {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession must be used inside SessionProvider");
  return ctx;
}

export function homeFor(user: Pick<User, "role">): string {
  return user.role === "OFFICER" ? "/batches" : "/dashboard";
}
