"use client";

import { CheckCircle2, Droplets, Languages, ShieldCheck, Thermometer, WifiOff, type LucideIcon } from "lucide-react";
import { useId } from "react";

import { LogoMark } from "@/components/common/logo";
import type { Lang } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Subtle maize-kernel texture for the green brand surfaces. */
function KernelPattern({ className }: { className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg className={cn("pointer-events-none absolute inset-0 h-full w-full", className)} aria-hidden>
      <defs>
        <pattern id={`k-${id}`} width="46" height="46" patternUnits="userSpaceOnUse" patternTransform="rotate(18)">
          <ellipse cx="12" cy="12" rx="4.2" ry="6" fill="#fff" opacity="0.07" />
          <ellipse cx="35" cy="34" rx="4.2" ry="6" fill="#FDE68A" opacity="0.08" />
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={`url(#k-${id})`} />
    </svg>
  );
}

function LanguageToggle({ tone = "light" }: { tone?: "light" | "dark" }) {
  const { t, lang, setLang } = useI18n();
  return (
    <div
      className={cn(
        "flex items-center gap-1 rounded-full p-1 text-xs",
        tone === "dark" ? "bg-white/10 ring-1 ring-white/20" : "bg-surface ring-1 ring-line",
      )}
      role="group"
      aria-label={t("common.language")}
    >
      <Languages className={cn("ml-1.5 size-3.5", tone === "dark" ? "text-white/70" : "text-ink-subtle")} aria-hidden />
      {(["sw", "en"] as Lang[]).map((l) => (
        <button
          key={l}
          type="button"
          onClick={() => setLang(l)}
          aria-pressed={lang === l}
          className={cn(
            "rounded-full px-3 py-1 font-semibold transition-colors cursor-pointer",
            lang === l
              ? tone === "dark"
                ? "bg-white text-primary-dark"
                : "bg-primary text-white"
              : tone === "dark"
                ? "text-white/80 hover:text-white"
                : "text-ink-muted hover:text-ink",
          )}
        >
          {t(`common.languageName.${l}`)}
        </button>
      ))}
    </div>
  );
}

function Wordmark({ light }: { light?: boolean }) {
  const { t } = useI18n();
  return (
    <div className="flex items-center gap-2.5">
      <LogoMark className={light ? "ring-2 ring-white/20 rounded-[10px]" : undefined} />
      <div className="leading-tight">
        <p className={cn("text-lg font-bold tracking-tight", light ? "text-white" : "text-primary-dark")}>KavuSalama</p>
        <p className={cn("text-[11px]", light ? "text-white/70" : "text-ink-subtle")}>{t("common.tagline")}</p>
      </div>
    </div>
  );
}

/** Clearly labelled illustration of how a reading is presented (not live data). */
function ExampleReading() {
  const { t } = useI18n();
  const value = 13.2;
  const criterion = 13.5;
  const pos = (v: number) => `${((v - 10) / 10) * 100}%`; // scale 10-20 %
  return (
    <figure className="rounded-2xl bg-white/[0.08] p-5 ring-1 ring-white/15 backdrop-blur-sm" aria-label={t("auth.exampleBadge")}>
      <div className="flex items-center justify-between gap-3">
        <span className="rounded-full bg-[#FDE68A] px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-primary-dark uppercase">
          {t("auth.exampleBadge")}
        </span>
        <span className="text-xs text-white/70">
          {t("auth.exampleLocation")} · {t("crop.MAIZE")}
        </span>
      </div>
      <div className="mt-4 flex items-end justify-between gap-4">
        <div>
          <p className="text-xs text-white/70">{t("measure.grainMoisture")}</p>
          <p className="tabular text-4xl font-bold text-white">{value.toFixed(1)}%</p>
        </div>
        <div className="flex gap-4 pb-1 text-sm text-white/85">
          <span className="flex items-center gap-1">
            <Thermometer className="size-4" aria-hidden />
            29.4°C
          </span>
          <span className="flex items-center gap-1">
            <Droplets className="size-4" aria-hidden />
            61%
          </span>
        </div>
      </div>
      <div className="relative mt-4 h-2 rounded-full bg-white/15" aria-hidden>
        <div className="absolute inset-y-0 left-0 rounded-full bg-[#86EFAC]" style={{ width: pos(value) }} />
        <div className="absolute -top-1.5 h-5 w-0.5 rounded bg-white" style={{ left: pos(criterion) }} />
      </div>
      <p className="mt-1.5 text-right text-[11px] text-white/70">{t("batches.criterionLabel", { value: criterion })}</p>
      <div className="mt-3 flex items-start gap-2 rounded-xl bg-white/10 p-3 text-sm text-white">
        <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[#86EFAC]" aria-hidden />
        <div>
          <p className="font-semibold">{t("monitoringStatus.PROCEED_WITH_CHECKS")}</p>
          <p className="text-xs text-white/75">{t("monitoringStatus.PROCEED_WITH_CHECKS_hint")}</p>
        </div>
      </div>
    </figure>
  );
}

function Point({ icon: Icon, children }: { icon: LucideIcon; children: React.ReactNode }) {
  return (
    <li className="flex items-center gap-3 text-white/90">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-white/10 ring-1 ring-white/15">
        <Icon className="size-4.5" aria-hidden />
      </span>
      {children}
    </li>
  );
}

export function AuthFrame({ children }: { children: React.ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="min-h-dvh bg-background lg:grid lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
      {/* Brand panel (desktop) */}
      <section className="relative hidden overflow-hidden bg-gradient-to-br from-primary-dark via-[#166534] to-primary lg:flex lg:flex-col lg:justify-between lg:p-12 xl:p-16">
        <KernelPattern />
        <div aria-hidden className="pointer-events-none absolute -top-32 -right-32 size-96 rounded-full border-[48px] border-[#FCD34D]/10" />
        <div aria-hidden className="pointer-events-none absolute -bottom-40 -left-24 size-[30rem] rounded-full bg-white/[0.04]" />
        <div className="relative flex items-center justify-between">
          <Wordmark light />
        </div>
        <div className="relative max-w-lg space-y-8">
          <div className="space-y-3">
            <h1 className="text-4xl leading-tight font-bold text-white xl:text-5xl">{t("auth.heroTitle")}</h1>
            <p className="text-base text-white/80">{t("auth.heroSubtitle")}</p>
          </div>
          <ul className="space-y-3">
            <Point icon={Droplets}>{t("auth.heroPoint1")}</Point>
            <Point icon={Thermometer}>{t("auth.heroPoint2")}</Point>
            <Point icon={WifiOff}>{t("auth.heroPoint3")}</Point>
          </ul>
          <ExampleReading />
        </div>
        <p className="relative flex max-w-lg items-start gap-2 text-xs text-white/65">
          <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t("disclaimer.short")}
        </p>
      </section>

      {/* Form side */}
      <section className="flex min-h-dvh flex-col">
        {/* Mobile hero band */}
        <div className="relative overflow-hidden bg-gradient-to-br from-primary-dark to-primary px-5 pt-5 pb-20 lg:hidden">
          <KernelPattern />
          <div className="relative flex items-center justify-between gap-3">
            <Wordmark light />
            <LanguageToggle tone="dark" />
          </div>
          <p className="relative mt-6 max-w-xs text-xl leading-snug font-bold text-white">{t("auth.heroTitle")}</p>
        </div>
        {/* Desktop top bar */}
        <div className="hidden justify-end px-10 pt-8 lg:flex">
          <LanguageToggle />
        </div>
        <div className="flex flex-1 justify-center px-4 lg:items-center lg:px-10">
          <div className="relative -mt-12 mb-8 w-full max-w-md rounded-2xl border border-line bg-surface p-6 shadow-xl shadow-primary-dark/5 sm:p-8 lg:mt-0 lg:mb-0 lg:border-0 lg:bg-transparent lg:p-0 lg:shadow-none">
            {children}
          </div>
        </div>
        <footer className="px-6 pt-2 pb-6 text-center text-xs text-ink-subtle lg:hidden">
          <p className="mx-auto flex max-w-sm items-start justify-center gap-1.5">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            {t("disclaimer.short")}
          </p>
        </footer>
      </section>
    </div>
  );
}

/** Shared heading for auth screens: icon badge + title + subtitle. */
export function AuthHeading({ icon: Icon, title, subtitle }: { icon?: LucideIcon; title: string; subtitle?: string }) {
  return (
    <div className="space-y-3">
      {Icon && (
        <span className="flex size-11 items-center justify-center rounded-xl bg-primary-soft text-primary">
          <Icon className="size-5" aria-hidden />
        </span>
      )}
      <div className="space-y-1">
        <h1 className="text-2xl font-bold sm:text-[1.7rem]">{title}</h1>
        {subtitle && <p className="text-sm leading-relaxed text-ink-muted">{subtitle}</p>}
      </div>
    </div>
  );
}
