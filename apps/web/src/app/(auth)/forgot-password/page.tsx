"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { authErrorKey } from "@/features/auth/errors";
import { api } from "@/lib/api/client";
import { useI18n } from "@/lib/i18n";

export default function ForgotPasswordPage() {
  const { t, tx } = useI18n();
  const [identifier, setIdentifier] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (identifier.trim().length < 3) {
      setError("validation.required");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await api.post("/auth/forgot-password", { identifier: identifier.trim() });
      setSent(true);
    } catch (err) {
      setError(authErrorKey(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold">{t("auth.forgotTitle")}</h1>
        <p className="text-sm text-ink-muted">{t("auth.forgotBody")}</p>
      </div>
      {sent ? (
        <Callout tone="success" role="status">{t("auth.forgotSent")}</Callout>
      ) : (
        <form onSubmit={submit} className="space-y-4" noValidate>
          {error && <Callout tone="danger" role="alert">{tx(error)}</Callout>}
          <Field id="identifier" label={t("auth.identifier")}>
            <Input value={identifier} onChange={(e) => setIdentifier(e.target.value)} autoComplete="username" />
          </Field>
          <Button type="submit" className="w-full" size="lg" loading={loading}>
            {t("auth.forgotSubmit")}
          </Button>
        </form>
      )}
      <Callout tone="info">{t("auth.forgotDevNote")}</Callout>
      <p className="text-center text-sm">
        <Link href="/login" className="font-semibold text-primary hover:underline">
          {t("auth.loginLink")}
        </Link>
      </p>
    </div>
  );
}
