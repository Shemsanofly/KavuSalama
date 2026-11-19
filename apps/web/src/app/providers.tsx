"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Toaster } from "sonner";

import { I18nProvider } from "@/lib/i18n";
import { SyncProvider } from "@/lib/offline/sync-provider";
import { SessionProvider } from "@/lib/session";

function useServiceWorker() {
  useEffect(() => {
    if (process.env.NODE_ENV !== "production" || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {
      /* PWA features unavailable; the app still works online */
    });
  }, []);
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        // "always": offline handling is done by the app itself (IndexedDB cache fallback for
        // reads, outbox for writes). TanStack's default ("online") would pause both offline.
        defaultOptions: {
          queries: { staleTime: 15_000, refetchOnWindowFocus: false, networkMode: "always" },
          mutations: { networkMode: "always" },
        },
      }),
  );
  useServiceWorker();
  return (
    <QueryClientProvider client={client}>
      <I18nProvider>
        <SessionProvider>
          <SyncProvider>
            {children}
            <Toaster position="top-center" richColors closeButton />
          </SyncProvider>
        </SessionProvider>
      </I18nProvider>
    </QueryClientProvider>
  );
}
