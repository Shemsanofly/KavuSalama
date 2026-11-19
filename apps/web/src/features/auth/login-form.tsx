"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import type { User } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { homeFor, useSession } from "@/lib/session";
import { authErrorKey } from "./errors";

const schema = z.object({
  identifier: z.string().trim().min(3, "validation.required"),
  password: z.string().min(1, "validation.required"),
});
type Values = z.infer<typeof schema>;

function safeNext(next: string | null): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/login") ? next : null;
}

export function LoginForm() {
  const { t, tx } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const { setUser, user, status } = useSession();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { identifier: "", password: "" } });
  const { errors, isSubmitting } = form.formState;

  useEffect(() => {
    if (status === "authenticated" && user) router.replace(safeNext(params.get("next")) ?? homeFor(user));
  }, [status, user, router, params]);

  const onSubmit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const res = await api.post<{ user: User }>("/auth/login", values);
      setUser(res.user);
      router.replace(safeNext(params.get("next")) ?? homeFor(res.user));
    } catch (err) {
      setError(authErrorKey(err));
    }
  });

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold">{t("auth.loginTitle")}</h1>
        <p className="text-sm text-ink-muted">{t("auth.loginSubtitle")}</p>
      </div>
      {error && <Callout tone="danger" role="alert">{tx(error)}</Callout>}
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field id="identifier" label={t("auth.identifier")} hint={t("auth.identifierHint")} error={errors.identifier && tx(errors.identifier.message!)}>
          <Input autoComplete="username" inputMode="email" {...form.register("identifier")} />
        </Field>
        <Field id="password" label={t("auth.password")} error={errors.password && tx(errors.password.message!)}>
          <Input type="password" autoComplete="current-password" {...form.register("password")} />
        </Field>
        <div className="flex justify-end">
          <Link href="/forgot-password" className="text-sm font-medium text-primary hover:underline">
            {t("auth.forgotLink")}
          </Link>
        </div>
        <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>
          {t("auth.loginSubmit")}
        </Button>
      </form>
      <p className="text-center text-sm text-ink-muted">
        {t("auth.noAccount")}{" "}
        <Link href="/register" className="font-semibold text-primary hover:underline">
          {t("auth.registerLink")}
        </Link>
      </p>
    </div>
  );
}
