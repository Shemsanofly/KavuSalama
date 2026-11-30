"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, ArrowRight, Check, Info, Mail, MapPin, Smartphone, UserRound, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Field } from "@/components/ui/field";
import { IconInput, Input, Select } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { ApiError, api } from "@/lib/api/client";
import type { User } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { AuthHeading } from "./auth-frame";
import { authErrorKey } from "./errors";
import { PasswordStrength } from "./password-strength";
import { TANZANIA_REGIONS } from "./regions";

export const passwordSchema = z
  .string()
  .min(8, "validation.passwordWeak")
  .regex(/[A-Za-z]/, "validation.passwordWeak")
  .regex(/[0-9]/, "validation.passwordWeak");

const schema = z
  .object({
    full_name: z.string().trim().min(2, "validation.required"),
    phone: z.union([z.literal(""), z.string().trim().regex(/^\+?[0-9\s\-()]{9,18}$/, "validation.invalidPhone")]),
    email: z.union([z.literal(""), z.string().trim().email("validation.invalidEmail")]),
    region: z.string().max(80).optional(),
    district: z.string().trim().max(80).optional(),
    village: z.string().trim().max(80).optional(),
    password: passwordSchema,
    confirm: z.string(),
    accept: z.boolean().refine((v) => v, "auth.acceptRequired"),
  })
  .refine((v) => v.email || v.phone, { message: "auth.contactRequired", path: ["phone"] })
  .refine((v) => v.password === v.confirm, { message: "auth.passwordMismatch", path: ["confirm"] });
type Values = z.infer<typeof schema>;

const STEP_FIELDS: (keyof Values)[][] = [
  ["full_name", "phone", "email", "region", "district", "village"],
  ["password", "confirm", "accept"],
];

function Stepper({ step }: { step: number }) {
  const { t } = useI18n();
  const steps = [t("auth.stepDetails"), t("auth.stepSecurity")];
  return (
    <div className="space-y-2">
      <p className="text-xs font-medium text-ink-subtle">{t("auth.stepOf", { n: step + 1, total: steps.length })}</p>
      <ol className="grid grid-cols-2 gap-2">
        {steps.map((label, i) => (
          <li key={label} aria-current={i === step ? "step" : undefined} className="space-y-1.5">
            <span className={cn("block h-1.5 rounded-full transition-colors", i <= step ? "bg-primary" : "bg-line")} />
            <span className={cn("flex items-center gap-1 text-xs font-semibold", i <= step ? "text-primary-dark" : "text-ink-subtle")}>
              {i < step && <Check className="size-3.5" aria-hidden />}
              {label}
            </span>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function RegisterForm() {
  const { t, tx, lang } = useI18n();
  const router = useRouter();
  const { setUser } = useSession();
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState(0);
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    mode: "onTouched",
    defaultValues: {
      full_name: "",
      phone: "",
      email: "",
      region: "",
      district: "",
      village: "",
      password: "",
      confirm: "",
      accept: false,
    },
  });
  const { errors, isSubmitting } = form.formState;
  const err = (k: keyof Values) => (errors[k]?.message ? tx(String(errors[k]!.message)) : undefined);
  const password = form.watch("password");
  const confirm = form.watch("confirm");

  async function next() {
    if (await form.trigger(STEP_FIELDS[0])) {
      setError(null);
      setStep(1);
    }
  }

  const onSubmit = form.handleSubmit(
    async ({ confirm: _c, accept: _a, ...values }) => {
      void _c;
      void _a;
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
        // Contact details are on step 1; validation problems there need the user back on it.
        if (e instanceof ApiError && (e.code === "account_exists" || e.code === "validation_error")) setStep(0);
      }
    },
    (errs) => {
      if (STEP_FIELDS[0].some((f) => f in errs)) setStep(0);
    },
  );

  return (
    <div className="space-y-6">
      <AuthHeading icon={UserPlus} title={t("auth.registerTitle")} subtitle={t("auth.registerSubtitle")} />
      <Stepper step={step} />
      {error && (
        <Callout tone="danger" role="alert">
          {tx(error)}
        </Callout>
      )}
      <form
        onSubmit={(e) => {
          if (step === 0) {
            e.preventDefault();
            void next();
          } else {
            void onSubmit(e);
          }
        }}
        className="space-y-4"
        noValidate
      >
        {step === 0 ? (
          <div className="space-y-4" data-testid="register-step-details">
            <Field id="full_name" label={t("auth.fullName")} error={err("full_name")}>
              <IconInput icon={<UserRound />} autoComplete="name" {...form.register("full_name")} />
            </Field>
            <Field id="phone" label={t("auth.phone")} hint={t("auth.phoneHint")} error={err("phone")}>
              <IconInput
                icon={<Smartphone />}
                type="tel"
                autoComplete="tel"
                inputMode="tel"
                placeholder={t("auth.phonePlaceholder")}
                {...form.register("phone")}
              />
            </Field>
            <Field id="email" label={t("auth.email")} optionalLabel={t("common.optional")} error={err("email")}>
              <IconInput icon={<Mail />} type="email" autoComplete="email" placeholder={t("auth.emailPlaceholder")} {...form.register("email")} />
            </Field>
            <Field id="region" label={t("auth.region")} optionalLabel={t("common.optional")}>
              <Select autoComplete="address-level1" {...form.register("region")}>
                <option value="">{t("auth.regionPlaceholder")}</option>
                {TANZANIA_REGIONS.map((r) => (
                  <option key={r} value={r}>
                    {r}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field id="district" label={t("auth.district")} optionalLabel={t("common.optional")}>
                <Input autoComplete="address-level2" {...form.register("district")} />
              </Field>
              <Field id="village" label={t("auth.village")} optionalLabel={t("common.optional")}>
                <IconInput icon={<MapPin />} {...form.register("village")} />
              </Field>
            </div>
            <Button type="submit" className="w-full" size="lg">
              {t("auth.continue")}
              <ArrowRight aria-hidden />
            </Button>
          </div>
        ) : (
          <div className="space-y-4" data-testid="register-step-security">
            <Field id="password" label={t("auth.password")} error={err("password")}>
              <PasswordInput autoComplete="new-password" {...form.register("password")} />
            </Field>
            <PasswordStrength password={password} confirm={confirm} />
            <Field id="confirm" label={t("auth.confirmPassword")} error={err("confirm")}>
              <PasswordInput autoComplete="new-password" {...form.register("confirm")} />
            </Field>
            <div className="space-y-1">
              <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-line bg-neutral-soft/60 p-3 text-sm leading-relaxed">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 shrink-0 accent-[var(--color-primary)]"
                  aria-invalid={errors.accept ? true : undefined}
                  aria-describedby={errors.accept ? "accept-error" : undefined}
                  {...form.register("accept")}
                />
                <span>{t("auth.acceptDisclaimer")}</span>
              </label>
              {errors.accept && (
                <p id="accept-error" role="alert" className="text-xs font-medium text-danger">
                  {err("accept")}
                </p>
              )}
            </div>
            <div className="flex flex-col-reverse gap-2 sm:flex-row">
              <Button type="button" variant="outline" size="lg" className="sm:w-auto" onClick={() => setStep(0)}>
                <ArrowLeft aria-hidden />
                {t("common.back")}
              </Button>
              <Button type="submit" size="lg" className="flex-1" loading={isSubmitting}>
                {t("auth.registerSubmit")}
              </Button>
            </div>
          </div>
        )}
      </form>
      <p className="flex items-start gap-2 rounded-xl bg-info-soft p-3 text-xs leading-relaxed text-info-ink">
        <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
        {t("auth.farmerOnlyNote")}
      </p>
      <p className="text-center text-sm text-ink-muted">
        {t("auth.haveAccount")}{" "}
        <Link href="/login" className="font-semibold text-primary hover:underline">
          {t("auth.loginLink")}
        </Link>
      </p>
    </div>
  );
}
