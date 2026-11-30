"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus, UserCheck, UserX } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { PasswordInput } from "@/components/ui/password-input";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, ApiError, qs } from "@/lib/api/client";
import type { Page, Role, User } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { useSession } from "@/lib/session";

export default function AdminUsersPage() {
  const { t, tx, lang } = useI18n();
  const { user: me } = useSession();
  const qc = useQueryClient();
  const [role, setRole] = useState<Role | "">("");
  const [createOpen, setCreateOpen] = useState(false);
  const [resetLink, setResetLink] = useState<string | null>(null);
  const [form, setForm] = useState({ full_name: "", email: "", phone: "", password: "", role: "FARMER" as Role });
  const { data, error, isLoading, refetch } = useCachedQuery<Page<User>>(["admin-users", role], `/admin/users${qs({ role, limit: 200 })}`);
  const invalidate = () => qc.invalidateQueries({ queryKey: ["admin-users"] });

  const create = useMutation({
    mutationFn: () => api.post<User>("/admin/users", { ...form, email: form.email || null, phone: form.phone || null }),
    onSuccess: () => {
      toast.success(t("admin.userCreated"));
      setCreateOpen(false);
      setForm({ full_name: "", email: "", phone: "", password: "", role: "FARMER" });
      void invalidate();
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : t("common.unknownError")),
  });
  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: string; is_active?: boolean; role?: Role }) => api.patch(`/admin/users/${id}`, body),
    onSuccess: () => {
      toast.success(t("admin.userUpdated"));
      void invalidate();
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : t("common.unknownError")),
  });
  const reset = useMutation({
    mutationFn: (id: string) => api.post<{ reset_token: string }>(`/admin/users/${id}/reset-token`),
    onSuccess: (r) => setResetLink(`${window.location.origin}/reset-password?token=${r.reset_token}`),
  });

  return (
    <>
      <PageHeader
        title={t("admin.usersTitle")}
        actions={
          <Button onClick={() => setCreateOpen(true)}>
            <Plus aria-hidden />
            {t("admin.createUser")}
          </Button>
        }
      />
      <div className="mb-3 sm:w-56">
        <Select value={role} onChange={(e) => setRole(e.target.value as Role | "")} aria-label={t("admin.filterRole")}>
          <option value="">{t("common.all")}</option>
          {(["FARMER", "OFFICER", "ADMIN"] as Role[]).map((r) => (
            <option key={r} value={r}>
              {tx(`roles.${r}`)}
            </option>
          ))}
        </Select>
      </div>
      {isLoading ? (
        <LoadingBlock rows={4} />
      ) : error || !data ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : (
        <Card>
          <Table>
            <THead>
              <TR>
                <TH>{t("auth.fullName")}</TH>
                <TH>{t("auth.identifier")}</TH>
                <TH>{t("admin.role")}</TH>
                <TH>{t("common.status")}</TH>
                <TH>{t("settings.memberSince")}</TH>
                <TH>{t("common.actions")}</TH>
              </TR>
            </THead>
            <TBody>
              {data.items.map((u) => (
                <TR key={u.id}>
                  <TD className="font-medium">{u.full_name}</TD>
                  <TD className="text-xs">
                    {u.email}
                    {u.phone && <span className="block text-ink-subtle">{u.phone}</span>}
                  </TD>
                  <TD>
                    <Select
                      className="h-8 w-40 text-xs"
                      value={u.role}
                      disabled={u.id === me?.id}
                      onChange={(e) => update.mutate({ id: u.id, role: e.target.value as Role })}
                      aria-label={t("admin.role")}
                    >
                      {(["FARMER", "OFFICER", "ADMIN"] as Role[]).map((r) => (
                        <option key={r} value={r}>
                          {tx(`roles.${r}`)}
                        </option>
                      ))}
                    </Select>
                  </TD>
                  <TD>
                    <Badge tone={u.is_active ? "success" : "neutral"}>{u.is_active ? t("admin.active") : t("admin.inactive")}</Badge>
                  </TD>
                  <TD className="text-xs whitespace-nowrap">{formatDate(u.created_at, lang)}</TD>
                  <TD>
                    <div className="flex gap-1">
                      {u.id !== me?.id && (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => update.mutate({ id: u.id, is_active: !u.is_active })}
                          aria-label={u.is_active ? t("admin.deactivate") : t("admin.activate")}
                          title={u.is_active ? t("admin.deactivate") : t("admin.activate")}
                        >
                          {u.is_active ? <UserX aria-hidden /> : <UserCheck aria-hidden />}
                        </Button>
                      )}
                      <Button size="sm" variant="ghost" onClick={() => reset.mutate(u.id)} title={t("admin.resetToken")} aria-label={t("admin.resetToken")}>
                        <KeyRound aria-hidden />
                      </Button>
                    </div>
                  </TD>
                </TR>
              ))}
            </TBody>
          </Table>
        </Card>
      )}

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent closeLabel={t("common.close")}>
          <DialogHeader>
            <DialogTitle>{t("admin.createUser")}</DialogTitle>
          </DialogHeader>
          <form
            className="space-y-3"
            onSubmit={(e) => {
              e.preventDefault();
              create.mutate();
            }}
          >
            <Field id="u-name" label={t("auth.fullName")}>
              <Input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required minLength={2} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field id="u-email" label={t("auth.email")}>
                <Input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
              </Field>
              <Field id="u-phone" label={t("auth.phone")}>
                <Input type="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              </Field>
            </div>
            <Field id="u-role" label={t("admin.role")}>
              <Select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as Role })}>
                {(["FARMER", "OFFICER", "ADMIN"] as Role[]).map((r) => (
                  <option key={r} value={r}>
                    {tx(`roles.${r}`)}
                  </option>
                ))}
              </Select>
            </Field>
            <Field id="u-pw" label={t("auth.password")} hint={t("auth.passwordHint")}>
              <PasswordInput autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} required />
            </Field>
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setCreateOpen(false)}>
                {t("common.cancel")}
              </Button>
              <Button type="submit" loading={create.isPending}>
                {t("common.create")}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(resetLink)} onOpenChange={(o) => !o && setResetLink(null)}>
        <DialogContent closeLabel={t("common.close")}>
          <DialogHeader>
            <DialogTitle>{t("admin.resetTokenTitle")}</DialogTitle>
          </DialogHeader>
          <Callout tone="warning">{t("admin.resetTokenNote")}</Callout>
          <code className="mt-3 block overflow-x-auto rounded-md bg-neutral-soft p-2 text-xs break-all">{resetLink}</code>
        </DialogContent>
      </Dialog>
    </>
  );
}
