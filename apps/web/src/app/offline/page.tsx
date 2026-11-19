"use client";

import { CloudOff } from "lucide-react";
import Link from "next/link";

import { Logo } from "@/components/common/logo";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";

/** Served by the service worker when a page is not available offline. */
export default function OfflinePage() {
  const { t } = useI18n();
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-5 p-6 text-center">
      <Logo />
      <div className="rounded-full bg-warning-soft p-4 text-warning">
        <CloudOff className="size-8" aria-hidden />
      </div>
      <h1 className="text-xl font-bold">{t("offline.pageTitle")}</h1>
      <p className="max-w-sm text-sm text-ink-muted">{t("offline.pageBody")}</p>
      <div className="flex gap-2">
        <Button variant="outline" onClick={() => window.location.reload()}>
          {t("common.retry")}
        </Button>
        <Button asChild>
          <Link href="/dashboard">{t("nav.dashboard")}</Link>
        </Button>
      </div>
    </main>
  );
}
