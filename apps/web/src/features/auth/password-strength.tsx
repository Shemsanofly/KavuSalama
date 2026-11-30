"use client";

import { Check, Circle } from "lucide-react";

import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Rules enforced by the API (services/api/app/schemas/auth.py). */
export function passwordRules(password: string) {
  return {
    length: password.length >= 8,
    mix: /[A-Za-z]/.test(password) && /[0-9]/.test(password),
  };
}

/** 0-4: guidance only; acceptance is decided by passwordRules (and the API). */
export function passwordScore(password: string): number {
  if (!password) return 0;
  const { length, mix } = passwordRules(password);
  let score = 0;
  if (length) score++;
  if (mix) score++;
  if (password.length >= 12) score++;
  if (/[A-Z]/.test(password) && /[a-z]/.test(password) && /[^A-Za-z0-9]/.test(password)) score++;
  return length && mix ? Math.max(score, 2) : Math.min(score, 1);
}

const LEVELS = [
  { key: "auth.strengthWeak", color: "bg-danger" },
  { key: "auth.strengthWeak", color: "bg-danger" },
  { key: "auth.strengthFair", color: "bg-warning" },
  { key: "auth.strengthGood", color: "bg-primary" },
  { key: "auth.strengthStrong", color: "bg-primary-dark" },
] as const;

function Rule({ ok, label }: { ok: boolean; label: string }) {
  return (
    <li className={cn("flex items-center gap-1.5", ok ? "text-primary-dark" : "text-ink-subtle")}>
      {ok ? <Check className="size-3.5" aria-hidden /> : <Circle className="size-3" aria-hidden />}
      <span>{label}</span>
      <span className="sr-only">{ok ? "✓" : "✗"}</span>
    </li>
  );
}

export function PasswordStrength({ password, confirm }: { password: string; confirm?: string }) {
  const { t, tx } = useI18n();
  const score = passwordScore(password);
  const rules = passwordRules(password);
  const level = LEVELS[score];
  return (
    <div className="space-y-2" data-testid="password-strength">
      <div className="flex gap-1" aria-hidden>
        {[1, 2, 3, 4].map((i) => (
          <span key={i} className={cn("h-1.5 flex-1 rounded-full transition-colors", password && i <= Math.max(score, 1) ? level.color : "bg-line")} />
        ))}
      </div>
      {password && (
        <p className="text-xs text-ink-muted" aria-live="polite">
          {t("auth.strength", { level: tx(level.key) })}
        </p>
      )}
      <ul className="grid grid-cols-1 gap-1 text-xs sm:grid-cols-2">
        <Rule ok={rules.length} label={t("auth.pwRuleLength")} />
        <Rule ok={rules.mix} label={t("auth.pwRuleMix")} />
        {confirm !== undefined && <Rule ok={Boolean(password) && password === confirm} label={t("auth.pwRuleMatch")} />}
      </ul>
    </div>
  );
}
