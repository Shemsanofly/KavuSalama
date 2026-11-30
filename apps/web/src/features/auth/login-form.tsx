"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowRight, Lock, LogIn, Mail, Smartphone, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { IconInput } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { api } from "@/lib/api/client";
import type { User } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { homeFor, useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { AuthHeading } from "./auth-frame";
import { authErrorKey } from "./errors";

type Method = "phone" | "email";
const PHONE_RE = /^\+?[0-9\s\-()]{9,18}$/;

const schema = z
  .object({
    method: z.enum(["phone", "email"]),
    identifier: z.string().trim().min(1, "validation.required"),
    password: z.string().min(1, "validation.required"),
  })
  .superRefine((v, ctx) => {
    if (!v.identifier) return;
    if (v.method === "phone" && !PHONE_RE.test(v.identifier)) {
      ctx.addIssue({ code: "custom", path: ["identifier"], message: "validation.invalidPhone" });
    }
    if (v.method === "email" && !z.string().email().safeParse(v.identifier).success) {
      ctx.addIssue({ code: "custom", path: ["identifier"], message: "validation.invalidEmail" });
    }
  });
type Values = z.infer<typeof schema>;

function safeNext(next: string | null): string | null {
  return next && next.startsWith("/") && !next.startsWith("//") && !next.startsWith("/login") ? next : null;
}

/** Segmented control: phone (default for farmers) or email. Changes keyboard + autocomplete. */
function MethodToggle({ value, onChange }: { value: Method; onChange: (m: Method) => void }) {
  const { t } = useI18n();
  const options: { id: Method; icon: typeof Mail; label: string }[] = [
    { id: "phone", icon: Smartphone, label: t("auth.usePhone") },
    { id: "email", icon: Mail, label: t("auth.useEmail") },
  ];
  return (
    <div className="grid grid-cols-2 gap-1 rounded-xl bg-neutral-soft p-1" role="radiogroup" aria-label={t("auth.loginMethod")}>
      {options.map(({ id, icon: Icon, label }) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={value === id}
          onClick={() => onChange(id)}
          className={cn(
            "flex h-10 items-center justify-center gap-2 rounded-lg text-sm font-semibold transition-all cursor-pointer",
            value === id ? "bg-surface text-primary-dark shadow-sm ring-1 ring-line" : "text-ink-muted hover:text-ink",
          )}
        >
          <Icon className="size-4" aria-hidden />
          {label}
        </button>
      ))}
    </div>
  );
}

export function LoginForm() {
  const { t, tx } = useI18n();
  const router = useRouter();
  const params = useSearchParams();
  const { setUser, user, status } = useSession();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { method: "phone", identifier: "", password: "" },
  });
  const { errors, isSubmitting } = form.formState;
  const method = form.watch("method");

  useEffect(() => {
    if (status === "authenticated" && user) router.replace(safeNext(params.get("next")) ?? homeFor(user));
  }, [status, user, router, params]);

  const switchMethod = (m: Method) => {
    form.setValue("method", m);
    form.setValue("identifier", "");
    form.clearErrors("identifier");
  };

  const onSubmit = form.handleSubmit(async ({ identifier, password }) => {
    setError(null);
    try {
      const res = await api.post<{ user: User }>("/auth/login", { identifier, password });
      setUser(res.user);
      router.replace(safeNext(params.get("next")) ?? homeFor(res.user));
    } catch (err) {
      setError(authErrorKey(err));
    }
  });

  return (
    <div className="space-y-6">
      <AuthHeading icon={LogIn} title={t("auth.welcomeBack")} subtitle={t("auth.loginSubtitle")} />
      {error && (
        <Callout tone="danger" role="alert">
          {tx(error)}
        </Callout>
      )}
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <MethodToggle value={method} onChange={switchMethod} />
        <Field
          id="identifier"
          label={method === "phone" ? t("auth.usePhone") : t("auth.useEmail")}
          error={errors.identifier && tx(errors.identifier.message!)}
        >
          <IconInput
            key={method}
            icon={method === "phone" ? <Smartphone /> : <Mail />}
            type={method === "phone" ? "tel" : "email"}
            inputMode={method === "phone" ? "tel" : "email"}
            autoComplete={method === "phone" ? "tel" : "username"}
            placeholder={method === "phone" ? t("auth.phonePlaceholder") : t("auth.emailPlaceholder")}
            {...form.register("identifier")}
          />
        </Field>
        <div className="space-y-1.5">
          <Field id="password" label={t("auth.password")} error={errors.password && tx(errors.password.message!)}>
            <PasswordInput autoComplete="current-password" {...form.register("password")} />
          </Field>
          <div className="flex justify-end">
            <Link href="/forgot-password" className="text-sm font-medium text-primary hover:underline">
              {t("auth.forgotLink")}
            </Link>
          </div>
        </div>
        <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>
          {t("auth.loginSubmit")}
          {!isSubmitting && <ArrowRight aria-hidden />}
        </Button>
        <p className="flex items-center justify-center gap-1.5 text-xs text-ink-subtle">
          <Lock className="size-3.5" aria-hidden />
          {t("auth.secureNote")}
        </p>
      </form>
      <div className="flex items-center gap-3 text-xs text-ink-subtle uppercase" aria-hidden>
        <span className="h-px flex-1 bg-line" />
        {t("auth.or")}
        <span className="h-px flex-1 bg-line" />
      </div>
      <div className="space-y-2 text-center">
        <p className="text-sm text-ink-muted">{t("auth.noAccount")}</p>
        <Button asChild variant="outline" size="lg" className="w-full">
          <Link href="/register">
            <UserPlus aria-hidden />
            {t("auth.createAccount")}
          </Link>
        </Button>
      </div>
    </div>
  );
}
