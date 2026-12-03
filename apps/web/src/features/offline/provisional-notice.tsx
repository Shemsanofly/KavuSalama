"use client";

import { CloudOff } from "lucide-react";

import { Callout } from "@/components/ui/callout";
import { formatDateTime } from "@/lib/format";
import { useI18n } from "@/lib/i18n";

/** Shown above advice that was computed on this phone while offline. */
export function ProvisionalNotice({ adviceAvailable, savedAt }: { adviceAvailable: boolean; savedAt: number | null }) {
  const { t, lang } = useI18n();
  return (
    <Callout tone="info" icon={<CloudOff className="size-4" aria-hidden />} title={t("offline.provisionalTitle")}>
      <p data-testid="provisional-notice">
        {adviceAvailable ? t("offline.provisionalBody") : t("offline.provisionalUnavailable")}
      </p>
      {adviceAvailable && savedAt && (
        <p className="mt-1 text-xs">{t("offline.rulesSavedAt", { date: formatDateTime(new Date(savedAt), lang) })}</p>
      )}
    </Callout>
  );
}
