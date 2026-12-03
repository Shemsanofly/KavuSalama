"use client";

import { BellOff, BellRing, WifiOff } from "lucide-react";

import type { DeviceIndicator } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { cn } from "@/lib/utils";

const LEDS = [
  { key: "green", on: "bg-[#22c55e] shadow-[0_0_10px_2px_rgba(34,197,94,0.65)]" },
  { key: "yellow", on: "bg-[#facc15] shadow-[0_0_10px_2px_rgba(250,204,21,0.65)]" },
  { key: "red", on: "bg-[#ef4444] shadow-[0_0_10px_2px_rgba(239,68,68,0.7)]" },
] as const;

export function useDeviceIndicator(deviceId: string | null | undefined) {
  return useCachedQuery<DeviceIndicator>(["device-indicator", deviceId], deviceId ? `/devices/${deviceId}/indicator` : null, {
    refetchInterval: 30_000,
  });
}

/** Mirror of the ESP32 node: three LEDs, buzzer state and the 0.96" OLED text. */
export function DeviceIndicatorPreview({ deviceId, compact = false }: { deviceId: string; compact?: boolean }) {
  const { t, tx } = useI18n();
  const { data } = useDeviceIndicator(deviceId);
  if (!data) return null;
  return (
    <section
      className="rounded-lg border border-line bg-neutral-soft/50 p-3"
      aria-label={t("devices.indicator")}
      data-testid="device-indicator"
      data-indicator={data.indicator}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold text-ink-muted">{t("devices.indicator")}</p>
        <span className={cn("flex items-center gap-1 text-xs", data.buzzer ? "font-semibold text-danger" : "text-ink-subtle")}>
          {data.buzzer ? <BellRing className="size-3.5 animate-pulse" aria-hidden /> : <BellOff className="size-3.5" aria-hidden />}
          {data.buzzer ? t("devices.buzzerOn") : t("devices.buzzerOff")}
        </span>
      </div>
      <div className={cn("mt-2 flex gap-3", compact ? "flex-col" : "flex-col sm:flex-row sm:items-center")}>
        <div className="flex items-center gap-2" role="img" aria-label={tx(`devices.led_${data.indicator}`)}>
          {LEDS.map((led) => (
            <span
              key={led.key}
              className={cn(
                "size-4 rounded-full border border-black/10 transition-all",
                data.indicator === led.key ? led.on : "bg-ink-subtle/25",
              )}
            />
          ))}
          <span className="ml-1 text-xs text-ink-muted">{tx(`devices.led_${data.indicator}`)}</span>
        </div>
        <pre
          className="min-w-0 flex-1 overflow-hidden rounded-md border-4 border-[#1f2937] bg-black px-2 py-1.5 font-mono text-[11px] leading-snug text-[#93c5fd]"
          aria-label="OLED"
        >
          {data.display_lines.join("\n")}
        </pre>
      </div>
      {data.local_rules && (
        <p className="mt-2 flex items-start gap-1.5 text-xs text-ink-muted" data-testid="device-local-rules">
          <WifiOff className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          {t("devices.localRules", {
            rh: data.local_rules.humidity_warning_pct,
            hours: data.local_rules.humidity_exposure_hours,
          })}
          {data.local_rules.max_storage_temp_c !== null && ` ${t("devices.localTemp", { temp: data.local_rules.max_storage_temp_c })}`}
        </p>
      )}
    </section>
  );
}
