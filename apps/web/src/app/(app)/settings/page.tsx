"use client";

import { useMutation } from "@tanstack/react-query";
import {
  Download,
  HardDrive,
  KeyRound,
  Languages,
  MessageSquareText,
  Trash2,
  UserRound,
} from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { DefinitionList, PageHeader } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { PasswordStrength } from "@/features/auth/password-strength";
import { passwordSchema } from "@/features/auth/register-form";
import { api, ApiError } from "@/lib/api/client";
import type { Lang, NotificationChannels, User } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { clearUserData } from "@/lib/offline/db";
import { useSync } from "@/lib/offline/sync-provider";
import { useCachedQuery } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";

type InstallPrompt = Event & { prompt: () => Promise<void> };

function SectionTitle({
  icon,
  children,
}: {
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <CardTitle className="flex items-center gap-2">
      <span className="text-primary [&_svg]:size-4">{icon}</span>
      {children}
    </CardTitle>
  );
}

/** Commands a farmer can text from a basic phone (two-way SMS). */
function SmsCommands({ number }: { number: string | null }) {
  const { t, lang } = useI18n();
  const sw = lang === "sw";
  const rows: [string, string][] = [
    [sw ? "KAVU MZ-1 13.2 13.8" : "DRY MZ-1 13.2 13.8", t("settings.smsCmdDry")],
    [sw ? "HALI" : "STATUS", t("settings.smsCmdStatus")],
    [sw ? "SAWA MZ-1" : "OK MZ-1", t("settings.smsCmdAck")],
    [sw ? "MSAADA" : "HELP", t("settings.smsCmdHelp")],
  ];
  return (
    <section
      className="space-y-2 rounded-md border border-line bg-neutral-soft/40 p-3 text-sm"
      data-testid="sms-commands"
    >
      <p className="flex items-center gap-2 font-semibold">
        <MessageSquareText className="size-4 text-primary" aria-hidden />
        {t("settings.smsCommandsTitle")}
      </p>
      <p className="text-xs text-ink-muted">
        {number
          ? t("settings.smsCommandsIntro", { number })
          : t("settings.smsCommandsIntroNoNumber")}
      </p>
      <dl className="grid gap-1.5">
        {rows.map(([cmd, label]) => (
          <div key={cmd} className="flex flex-wrap items-baseline gap-x-2">
            <dt>
              <code className="rounded bg-surface px-1.5 py-0.5 font-mono text-xs font-semibold">
                {cmd}
              </code>
            </dt>
            <dd className="text-xs text-ink-muted">{label}</dd>
          </div>
        ))}
      </dl>
      <p className="text-xs text-ink-subtle">{t("settings.smsCommandsNote")}</p>
    </section>
  );
}

export default function SettingsPage() {
  const { t, tx, lang, setLang } = useI18n();
  const { user, setUser } = useSession();
  const { pendingCount } = useSync();
  const [profile, setProfile] = useState({
    full_name: "",
    phone: "",
    region: "",
    district: "",
    village: "",
    farm_size_acres: "",
  });
  const [pw, setPw] = useState({ current: "", next: "" });
  const [installEvent, setInstallEvent] = useState<InstallPrompt | null>(null);
  const channels = useCachedQuery<NotificationChannels>(
    ["notification-channels"],
    "/notifications/channels",
  );

  useEffect(() => {
    if (!user) return;
    setProfile({
      full_name: user.full_name,
      phone: user.phone ?? "",
      region: user.farmer_profile?.region ?? "",
      district: user.farmer_profile?.district ?? "",
      village: user.farmer_profile?.village ?? "",
      farm_size_acres: user.farmer_profile?.farm_size_acres
        ? String(user.farmer_profile.farm_size_acres)
        : "",
    });
  }, [user]);

  useEffect(() => {
    const handler = (e: Event) => {
      e.preventDefault();
      setInstallEvent(e as InstallPrompt);
    };
    window.addEventListener("beforeinstallprompt", handler);
    return () => window.removeEventListener("beforeinstallprompt", handler);
  }, []);

  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api.patch<User>("/auth/me", body),
    onSuccess: (u) => {
      setUser(u);
      toast.success(t("settings.saved"));
    },
    onError: (err) =>
      toast.error(
        err instanceof ApiError ? err.message : t("common.unknownError"),
      ),
  });
  const changePw = useMutation({
    mutationFn: () =>
      api.post("/auth/change-password", {
        current_password: pw.current,
        new_password: pw.next,
      }),
    onSuccess: () => {
      setPw({ current: "", next: "" });
      toast.success(t("settings.passwordChanged"));
    },
    onError: (err) =>
      toast.error(
        err instanceof ApiError && err.code === "invalid_current_password"
          ? t("settings.invalid_current_password")
          : t("common.unknownError"),
      ),
  });

  if (!user) return null;
  const isFarmer = user.role === "FARMER";
  const prefs = user.notification_preferences;

  return (
    <>
      <PageHeader title={t("settings.title")} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <SectionTitle icon={<UserRound />}>
              {t("settings.profile")}
            </SectionTitle>
          </CardHeader>
          <CardContent>
            <form
              className="space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                save.mutate({
                  full_name: profile.full_name,
                  phone: profile.phone || null,
                  ...(isFarmer
                    ? {
                        region: profile.region || null,
                        district: profile.district || null,
                        village: profile.village || null,
                        farm_size_acres: profile.farm_size_acres
                          ? Number(profile.farm_size_acres)
                          : null,
                      }
                    : {}),
                });
              }}
            >
              <Field id="full_name" label={t("auth.fullName")}>
                <Input
                  value={profile.full_name}
                  onChange={(e) =>
                    setProfile({ ...profile, full_name: e.target.value })
                  }
                  minLength={2}
                  required
                />
              </Field>
              <Field id="phone" label={t("auth.phone")}>
                <Input
                  type="tel"
                  value={profile.phone}
                  onChange={(e) =>
                    setProfile({ ...profile, phone: e.target.value })
                  }
                />
              </Field>
              {isFarmer && (
                <>
                  <div className="grid grid-cols-2 gap-3">
                    <Field id="region" label={t("auth.region")}>
                      <Input
                        value={profile.region}
                        onChange={(e) =>
                          setProfile({ ...profile, region: e.target.value })
                        }
                      />
                    </Field>
                    <Field id="district" label={t("auth.district")}>
                      <Input
                        value={profile.district}
                        onChange={(e) =>
                          setProfile({ ...profile, district: e.target.value })
                        }
                      />
                    </Field>
                  </div>
                  <div className="grid grid-cols-2 gap-3">
                    <Field id="village" label={t("auth.village")}>
                      <Input
                        value={profile.village}
                        onChange={(e) =>
                          setProfile({ ...profile, village: e.target.value })
                        }
                      />
                    </Field>
                    <Field id="farm" label={t("settings.farmSize")}>
                      <Input
                        inputMode="decimal"
                        value={profile.farm_size_acres}
                        onChange={(e) =>
                          setProfile({
                            ...profile,
                            farm_size_acres: e.target.value,
                          })
                        }
                      />
                    </Field>
                  </div>
                </>
              )}
              <Button type="submit" loading={save.isPending}>
                {t("common.save")}
              </Button>
            </form>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <SectionTitle icon={<Languages />}>
                {t("settings.preferences")}
              </SectionTitle>
            </CardHeader>
            <CardContent className="space-y-5">
              <div className="space-y-2">
                <p className="text-sm font-medium">{t("settings.language")}</p>
                <div
                  className="flex gap-2"
                  role="radiogroup"
                  aria-label={t("settings.language")}
                >
                  {(["sw", "en"] as Lang[]).map((l) => (
                    <button
                      key={l}
                      type="button"
                      role="radio"
                      aria-checked={lang === l}
                      onClick={() => {
                        setLang(l);
                        save.mutate({ preferred_language: l });
                      }}
                      className={cn(
                        "flex-1 rounded-md border px-3 py-2 text-sm font-semibold cursor-pointer",
                        lang === l
                          ? "border-primary bg-primary-soft text-primary-dark"
                          : "border-line-strong text-ink-muted",
                      )}
                    >
                      {t(`common.languageName.${l}`)}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-2">
                <p className="text-sm font-medium">
                  {t("settings.notifications")}
                </p>
                {(["in_app", "sms", "email"] as const).map((ch) => {
                  const info = channels.data?.[ch];
                  const available = ch === "in_app" || Boolean(info?.available);
                  return (
                    <label
                      key={ch}
                      className="flex items-center justify-between gap-3 rounded-md border border-line px-3 py-2 text-sm"
                    >
                      <span className="min-w-0">
                        {t(
                          ch === "in_app"
                            ? "settings.inApp"
                            : ch === "sms"
                              ? "settings.sms"
                              : "settings.email",
                        )}
                        {!available && (
                          <Badge tone="neutral" className="ml-2">
                            {t("settings.channelNotConfigured")}
                          </Badge>
                        )}
                        {ch === "sms" && available && (
                          <Badge
                            tone={
                              channels.data?.sms.provider === "console" ? "info" : "success"
                            }
                            className="ml-2"
                          >
                            {channels.data?.sms.provider === "huawei"
                              ? t("settings.smsVia")
                              : channels.data?.sms.provider === "africastalking"
                                ? t("settings.smsViaAfricasTalking")
                                : t("settings.smsConsole")}
                          </Badge>
                        )}
                        {ch === "sms" && available && (
                          <span className="mt-0.5 block text-xs text-ink-subtle">
                            {user.phone
                              ? t("settings.smsHint")
                              : t("settings.smsNeedsPhone")}
                          </span>
                        )}
                      </span>
                      <input
                        type="checkbox"
                        className="size-4 accent-[var(--color-primary)]"
                        checked={Boolean(prefs[ch])}
                        disabled={!available}
                        onChange={(e) =>
                          save.mutate({
                            notification_preferences: {
                              [ch]: e.target.checked,
                            },
                          })
                        }
                      />
                    </label>
                  );
                })}
              </div>
              {user.role === "FARMER" && channels.data?.sms_commands?.available && (
                <SmsCommands number={channels.data.sms_commands.number} />
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <SectionTitle icon={<KeyRound />}>
                {t("settings.changePassword")}
              </SectionTitle>
            </CardHeader>
            <CardContent>
              <form
                className="space-y-3"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!passwordSchema.safeParse(pw.next).success)
                    return void toast.error(t("validation.passwordWeak"));
                  changePw.mutate();
                }}
              >
                <Field id="current" label={t("settings.currentPassword")}>
                  <PasswordInput
                    autoComplete="current-password"
                    value={pw.current}
                    onChange={(e) => setPw({ ...pw, current: e.target.value })}
                    required
                  />
                </Field>
                <Field id="next" label={t("auth.newPassword")}>
                  <PasswordInput
                    autoComplete="new-password"
                    value={pw.next}
                    onChange={(e) => setPw({ ...pw, next: e.target.value })}
                    required
                  />
                </Field>
                <PasswordStrength password={pw.next} />
                <Button
                  type="submit"
                  variant="outline"
                  loading={changePw.isPending}
                >
                  {t("settings.changePassword")}
                </Button>
              </form>
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader>
            <SectionTitle icon={<HardDrive />}>
              {t("settings.devicePrefs")}
            </SectionTitle>
            <CardDescription>{t("settings.devicePrefsHint")}</CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {installEvent && (
              <Button
                variant="secondary"
                onClick={() =>
                  void installEvent.prompt().then(() => setInstallEvent(null))
                }
              >
                <Download aria-hidden />
                {t("settings.installApp")}
              </Button>
            )}
            <Button
              variant="outline"
              onClick={async () => {
                if (
                  pendingCount > 0 &&
                  !window.confirm(t("settings.clearOfflineConfirm"))
                )
                  return;
                await clearUserData(user.id, true);
                toast.success(t("settings.cleared"));
              }}
            >
              <Trash2 aria-hidden />
              {t("settings.clearOffline")}
            </Button>
            {!installEvent && (
              <p className="w-full text-xs text-ink-subtle">
                {t("settings.installHint")}
              </p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{t("settings.account")}</CardTitle>
          </CardHeader>
          <CardContent>
            <DefinitionList
              items={[
                { label: t("auth.email"), value: user.email ?? "—" },
                { label: t("settings.role"), value: tx(`roles.${user.role}`) },
                {
                  label: t("settings.memberSince"),
                  value: formatDate(user.created_at, lang),
                },
              ]}
            />
          </CardContent>
        </Card>
      </div>
    </>
  );
}
