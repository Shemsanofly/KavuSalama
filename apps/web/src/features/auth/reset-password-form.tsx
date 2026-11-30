"use client";

import { ArrowLeft, KeyRound } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { PasswordInput } from "@/components/ui/password-input";
import { api } from "@/lib/api/client";
import { useI18n } from "@/lib/i18n";
import { AuthHeading } from "./auth-frame";
import { authErrorKey } from "./errors";
import { PasswordStrength } from "./password-strength";
import { passwordSchema } from "./register-form";

export function ResetPasswordForm() {
  const { t, tx } = useI18n();
  const token = useSearchParams().get("token");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const [loading, setLoading] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!passwordSchema.safeParse(password).success) return setError("validation.passwordWeak");
    if (password !== confirm) return setError("auth.passwordMismatch");
    setLoading(true);
    setError(null);
    try {
      await api.post("/auth/reset-password", { token, new_password: password });
      setDone(true);
    } catch (err) {
      setError(authErrorKey(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <AuthHeading icon={KeyRound} title={t("auth.resetTitle")} subtitle={t("auth.resetSubtitle")} />
      {!token ? (
        <Callout tone="danger">{t("auth.resetMissingToken")}</Callout>
      ) : done ? (
        <div className="space-y-4">
          <Callout tone="success" role="status">
            {t("auth.resetSuccess")}
          </Callout>
          <Button asChild size="lg" className="w-full">
            <Link href="/login">{t("auth.loginLink")}</Link>
          </Button>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {error && (
            <Callout tone="danger" role="alert">
              {tx(error)}
            </Callout>
          )}
          <Field id="new_password" label={t("auth.newPassword")}>
            <PasswordInput autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <PasswordStrength password={password} confirm={confirm} />
          <Field id="confirm" label={t("auth.confirmPassword")}>
            <PasswordInput autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </Field>
          <Button type="submit" className="w-full" size="lg" loading={loading}>
            {t("auth.resetSubmit")}
          </Button>
        </form>
      )}
      <Link href="/login" className="flex items-center justify-center gap-1.5 text-sm font-semibold text-primary hover:underline">
        <ArrowLeft className="size-4" aria-hidden />
        {t("auth.backToLogin")}
      </Link>
    </div>
  );
}
