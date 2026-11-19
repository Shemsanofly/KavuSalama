"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import { useI18n } from "@/lib/i18n";
import { authErrorKey } from "./errors";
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
    const parsed = passwordSchema.safeParse(password);
    if (!parsed.success) return setError("validation.passwordWeak");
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
      <h1 className="text-2xl font-bold">{t("auth.resetTitle")}</h1>
      {!token ? (
        <Callout tone="danger">{t("auth.resetMissingToken")}</Callout>
      ) : done ? (
        <Callout tone="success" role="status">{t("auth.resetSuccess")}</Callout>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {error && <Callout tone="danger" role="alert">{tx(error)}</Callout>}
          <Field id="new_password" label={t("auth.newPassword")} hint={t("auth.passwordHint")}>
            <Input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </Field>
          <Field id="confirm" label={t("auth.confirmPassword")}>
            <Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
          </Field>
          <Button type="submit" className="w-full" size="lg" loading={loading}>
            {t("auth.resetSubmit")}
          </Button>
        </form>
      )}
      <p className="text-center text-sm">
        <Link href="/login" className="font-semibold text-primary hover:underline">
          {t("auth.loginLink")}
        </Link>
      </p>
    </div>
  );
}
