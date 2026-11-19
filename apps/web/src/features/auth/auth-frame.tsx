"use client";

import { Droplets, ShieldCheck, Thermometer, WifiOff } from "lucide-react";

import { Logo } from "@/components/common/logo";
import type { Lang } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export function AuthFrame({ children }: { children: React.ReactNode }) {
  const { t, lang, setLang } = useI18n();
  const points =
    lang === "sw"
      ? [
          { icon: Droplets, text: "Fuatilia unyevu wa nafaka unapokausha" },
          { icon: Thermometer, text: "Joto na unyevu wa hewa ghalani, mfululizo" },
          { icon: WifiOff, text: "Inafanya kazi hata bila mtandao" },
        ]
      : [
          { icon: Droplets, text: "Track grain moisture while drying" },
          { icon: Thermometer, text: "Continuous store temperature and humidity" },
          { icon: WifiOff, text: "Works even without a connection" },
        ];
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
      <section className="relative hidden overflow-hidden bg-primary-dark p-10 text-white lg:flex lg:flex-col lg:justify-between">
        <div
          aria-hidden
          className="pointer-events-none absolute -right-24 -bottom-24 size-[28rem] rounded-full border-[40px] border-white/5"
        />
        <div aria-hidden className="pointer-events-none absolute top-16 -right-10 size-40 rounded-full bg-[#FCD34D]/10" />
        <div className="flex items-center gap-3">
          <Logo className="[&_p:first-child]:text-white [&_p:last-child]:text-white/70" subtitle={t("common.tagline")} />
        </div>
        <div className="relative max-w-md space-y-6">
          <h1 className="text-3xl leading-tight font-bold text-white">
            {lang === "sw" ? "Kausha vizuri. Hifadhi kwa uangalifu." : "Dry well. Store with care."}
          </h1>
          <ul className="space-y-3">
            {points.map(({ icon: Icon, text }) => (
              <li key={text} className="flex items-center gap-3 text-white/90">
                <span className="rounded-md bg-white/10 p-2">
                  <Icon className="size-4" aria-hidden />
                </span>
                {text}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative flex max-w-md items-start gap-2 text-xs text-white/70">
          <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t("disclaimer.short")}
        </p>
      </section>
      <section className="flex flex-col px-4 py-6 sm:px-8">
        <div className="flex items-center justify-between">
          <div className="lg:invisible">
            <Logo />
          </div>
          <div className="flex rounded-md border border-line bg-surface p-0.5 text-xs" role="group" aria-label={t("common.language")}>
            {(["sw", "en"] as Lang[]).map((l) => (
              <button
                key={l}
                type="button"
                onClick={() => setLang(l)}
                aria-pressed={lang === l}
                className={cn("rounded px-2.5 py-1 font-semibold cursor-pointer", lang === l ? "bg-primary text-white" : "text-ink-muted")}
              >
                {t(`common.languageName.${l}`)}
              </button>
            ))}
          </div>
        </div>
        <div className="flex flex-1 items-center justify-center py-8">
          <div className="w-full max-w-sm">{children}</div>
        </div>
        <p className="text-center text-xs text-ink-subtle lg:hidden">{t("disclaimer.short")}</p>
      </section>
    </div>
  );
}
