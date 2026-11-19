"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import type { User } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { authErrorKey } from "./errors";

export const passwordSchema = z
  .string()
  .min(8, "validation.passwordWeak")
  .regex(/[A-Za-z]/, "validation.passwordWeak")
  .regex(/[0-9]/, "validation.passwordWeak");

const schema = z
  .object({
    full_name: z.string().trim().min(2, "validation.required"),
    email: z.union([z.literal(""), z.string().trim().email("validation.invalidEmail")]),
    phone: z.union([z.literal(""), z.string().trim().regex(/^\+?[0-9\s\-()]{9,18}$/, "validation.invalidPhone")]),
    password: passwordSchema,
    confirm: z.string(),
    region: z.string().trim().max(80).optional(),
    district: z.string().trim().max(80).optional(),
    village: z.string().trim().max(80).optional(),
  })
  .refine((v) => v.email || v.phone, { message: "auth.contactRequired", path: ["phone"] })
  .refine((v) => v.password === v.confirm, { message: "auth.passwordMismatch", path: ["confirm"] });
type Values = z.infer<typeof schema>;

export function RegisterForm() {
  const { t, tx, lang } = useI18n();
  const router = useRouter();
  const { setUser } = useSession();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", email: "", phone: "", password: "", confirm: "", region: "", district: "", village: "" },
  });
  const { errors, isSubmitting } = form.formState;
  const err = (k: keyof Values) => (errors[k]?.message ? tx(errors[k]!.message!) : undefined);

  const onSubmit = form.handleSubmit(async (formValues) => {
    const { confirm, ...values } = formValues;
    void confirm;
    setError(null);
    try {
      const res = await api.post<{ user: User }>("/auth/register", {
        ...values,
        email: values.email || null,
        phone: values.phone || null,
        region: values.region || null,
        district: values.district || null,
        village: values.village || null,
        preferred_language: lang,
      });
      setUser(res.user);
      router.replace("/dashboard");
    } catch (e) {
      setError(authErrorKey(e));
    }
  });

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-bold">{t("auth.registerTitle")}</h1>
        <p className="text-sm text-ink-muted">{t("auth.contactHint")}</p>
      </div>
      {error && <Callout tone="danger" role="alert">{tx(error)}</Callout>}
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <Field id="full_name" label={t("auth.fullName")} error={err("full_name")}>
          <Input autoComplete="name" {...form.register("full_name")} />
        </Field>
        <Field id="phone" label={t("auth.phone")} hint={t("auth.identifierHint")} error={err("phone")}>
          <Input type="tel" autoComplete="tel" inputMode="tel" {...form.register("phone")} />
        </Field>
        <Field id="email" label={t("auth.email")} optionalLabel={t("common.optional")} error={err("email")}>
          <Input type="email" autoComplete="email" {...form.register("email")} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field id="region" label={t("auth.region")} optionalLabel={t("common.optional")}>
            <Input autoComplete="address-level1" {...form.register("region")} />
          </Field>
          <Field id="district" label={t("auth.district")} optionalLabel={t("common.optional")}>
            <Input autoComplete="address-level2" {...form.register("district")} />
          </Field>
        </div>
        <Field id="village" label={t("auth.village")} optionalLabel={t("common.optional")}>
          <Input {...form.register("village")} />
        </Field>
        <Field id="password" label={t("auth.password")} hint={t("auth.passwordHint")} error={err("password")}>
          <Input type="password" autoComplete="new-password" {...form.register("password")} />
        </Field>
        <Field id="confirm" label={t("auth.confirmPassword")} error={err("confirm")}>
          <Input type="password" autoComplete="new-password" {...form.register("confirm")} />
        </Field>
        <Button type="submit" className="w-full" size="lg" loading={isSubmitting}>
          {t("auth.registerSubmit")}
        </Button>
      </form>
      <p className="text-center text-sm text-ink-muted">
        {t("auth.haveAccount")}{" "}
        <Link href="/login" className="font-semibold text-primary hover:underline">
          {t("auth.loginLink")}
        </Link>
      </p>
    </div>
  );
}
