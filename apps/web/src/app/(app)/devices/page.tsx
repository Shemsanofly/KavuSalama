"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Battery, Copy, Cpu, KeyRound, Link2, Link2Off, Plus, Signal } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { CachedDataNotice, EmptyState, ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { ConnectionBadge, FreshnessIndicator, SimulatedBadge } from "@/components/common/status";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { useBatches } from "@/features/batches/hooks";
import { DeviceIndicatorPreview } from "@/features/devices/device-indicator";
import { api, ApiError } from "@/lib/api/client";
import type { Device, DeviceCredentials, Page, User } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n";
import { useCachedQuery } from "@/lib/queries";
import { useSession } from "@/lib/session";

function CredentialsDialog({ creds, onClose }: { creds: DeviceCredentials | null; onClose: () => void }) {
  const { t } = useI18n();
  return (
    <Dialog open={Boolean(creds)} onOpenChange={(o) => !o && onClose()}>
      <DialogContent closeLabel={t("common.close")}>
        <DialogHeader>
          <DialogTitle>{t("devices.credentialsTitle")}</DialogTitle>
          <DialogDescription>{creds?.device.device_code}</DialogDescription>
        </DialogHeader>
        <Callout tone="warning">{t("devices.credentialsNote")}</Callout>
        <div className="mt-3 flex items-center gap-2">
          <code className="flex-1 overflow-x-auto rounded-md bg-neutral-soft p-2 font-mono text-xs" data-testid="device-key">
            {creds?.api_key}
          </code>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void navigator.clipboard?.writeText(creds?.api_key ?? "").then(() => toast.success(t("devices.copied")))}
          >
            <Copy aria-hidden />
            {t("devices.copy")}
          </Button>
        </div>
        <DialogFooter>
          <Button onClick={onClose}>{t("common.close")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function RegisterDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: (c: DeviceCredentials) => void }) {
  const { t } = useI18n();
  const farmers = useCachedQuery<Page<User>>(["admin-users", "FARMER"], "/admin/users?role=FARMER&limit=200", { enabled: open });
  const [form, setForm] = useState({ device_code: "", name: "", iotda_device_id: "", firmware_version: "", owner_id: "", is_simulator: false, notes: "" });
  const create = useMutation({
    mutationFn: () =>
      api.post<DeviceCredentials>("/devices", {
        ...form,
        iotda_device_id: form.iotda_device_id || null,
        firmware_version: form.firmware_version || null,
        owner_id: form.owner_id || null,
        notes: form.notes || null,
      }),
    onSuccess: (c) => {
      toast.success(t("devices.registered"));
      onCreated(c);
      onOpenChange(false);
      setForm({ device_code: "", name: "", iotda_device_id: "", firmware_version: "", owner_id: "", is_simulator: false, notes: "" });
    },
    onError: (err) => toast.error(err instanceof ApiError ? err.message : t("common.unknownError")),
  });
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) =>
    setForm((f) => ({ ...f, [k]: e.target.type === "checkbox" ? (e.target as HTMLInputElement).checked : e.target.value }));
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent closeLabel={t("common.close")}>
        <DialogHeader>
          <DialogTitle>{t("devices.register")}</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <div className="grid grid-cols-2 gap-3">
            <Field id="device_code" label={t("devices.code")}>
              <Input value={form.device_code} onChange={set("device_code")} placeholder="KS-001" required pattern="[A-Za-z0-9_\-]+" />
            </Field>
            <Field id="firmware" label={t("devices.firmware")} optionalLabel={t("common.optional")}>
              <Input value={form.firmware_version} onChange={set("firmware_version")} />
            </Field>
          </div>
          <Field id="name" label={t("devices.name")}>
            <Input value={form.name} onChange={set("name")} required minLength={2} />
          </Field>
          <Field id="iotda" label={t("devices.iotdaId")} hint={t("devices.iotdaHint")} optionalLabel={t("common.optional")}>
            <Input value={form.iotda_device_id} onChange={set("iotda_device_id")} />
          </Field>
          <Field id="owner" label={t("devices.owner")} optionalLabel={t("common.optional")}>
            <Select value={form.owner_id} onChange={set("owner_id")}>
              <option value="">—</option>
              {farmers.data?.items.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.full_name} ({u.phone ?? u.email})
                </option>
              ))}
            </Select>
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={form.is_simulator} onChange={set("is_simulator")} className="size-4 accent-[var(--color-primary)]" />
            {t("devices.simulator")}
          </label>
          <Field id="dev-notes" label={t("batches.notes")} optionalLabel={t("common.optional")}>
            <Textarea rows={2} value={form.notes} onChange={set("notes")} />
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" loading={create.isPending}>
              {t("devices.register")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function PairDialog({ device, onClose }: { device: Device | null; onClose: () => void }) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const batches = useBatches({ limit: 200 });
  const [batchId, setBatchId] = useState("");
  const pair = useMutation({
    mutationFn: (id: string | null) => api.post<Device>(`/devices/${device!.id}/assign`, { batch_id: id }),
    onSuccess: (_d, id) => {
      toast.success(id ? t("devices.paired") : t("devices.unpaired"));
      void qc.invalidateQueries({ queryKey: ["devices"] });
      void qc.invalidateQueries({ queryKey: ["batches"] });
      onClose();
    },
    onError: (err) =>
      toast.error(err instanceof ApiError && ["owner_mismatch", "batch_closed"].includes(err.code) ? t(`devices.${err.code}` as "devices.owner_mismatch") : t("common.unknownError")),
  });
  const options = (batches.data?.items ?? []).filter(
    (b) => b.status !== "CLOSED" && (!device?.owner_id || b.owner_id === device.owner_id),
  );
  return (
    <Dialog open={Boolean(device)} onOpenChange={(o) => !o && onClose()}>
      <DialogContent closeLabel={t("common.close")}>
        <DialogHeader>
          <DialogTitle>{t("devices.pairTitle", { code: device?.device_code ?? "" })}</DialogTitle>
        </DialogHeader>
        <Field id="pair-batch" label={t("monitoring.selectBatch")}>
          <Select value={batchId} onChange={(e) => setBatchId(e.target.value)}>
            <option value="">—</option>
            {options.map((b) => (
              <option key={b.id} value={b.id}>
                {b.batch_code} — {b.storage_location}
              </option>
            ))}
          </Select>
        </Field>
        <DialogFooter>
          {device?.assigned_batch_id && (
            <Button variant="outline" onClick={() => pair.mutate(null)} loading={pair.isPending && pair.variables === null}>
              <Link2Off aria-hidden />
              {t("devices.unpair")}
            </Button>
          )}
          <Button disabled={!batchId} onClick={() => pair.mutate(batchId)} loading={pair.isPending && pair.variables === batchId}>
            <Link2 aria-hidden />
            {t("devices.pair")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export default function DevicesPage() {
  const { t } = useI18n();
  const { user } = useSession();
  const qc = useQueryClient();
  const isAdmin = user?.role === "ADMIN";
  const { data, error, isLoading, refetch, cachedAt } = useCachedQuery<Page<Device>>(["devices"], "/devices?limit=200", {
    refetchInterval: 60_000,
  });
  const [registerOpen, setRegisterOpen] = useState(false);
  const [creds, setCreds] = useState<DeviceCredentials | null>(null);
  const [pairing, setPairing] = useState<Device | null>(null);
  const rotate = useMutation({
    mutationFn: (id: string) => api.post<DeviceCredentials>(`/devices/${id}/credentials`),
    onSuccess: (c) => {
      setCreds(c);
      void qc.invalidateQueries({ queryKey: ["devices"] });
    },
  });

  return (
    <>
      <PageHeader
        title={t("devices.title")}
        description={t("devices.subtitle")}
        actions={
          isAdmin && (
            <Button onClick={() => setRegisterOpen(true)}>
              <Plus aria-hidden />
              {t("devices.register")}
            </Button>
          )
        }
      />
      <CachedDataNotice cachedAt={cachedAt} />
      {isLoading ? (
        <LoadingBlock rows={3} />
      ) : error ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : !data?.items.length ? (
        <EmptyState icon={<Cpu className="size-6" aria-hidden />} title={isAdmin ? t("devices.empty") : t("devices.emptyFarmer")} />
      ) : (
        <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {data.items.map((d) => (
            <Card key={d.id} className="flex flex-col p-4" data-testid="device-card">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="font-mono font-semibold">{d.device_code}</p>
                  <p className="truncate text-sm text-ink-muted">{d.name}</p>
                </div>
                <ConnectionBadge status={d.connection_status} />
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {d.is_simulator && <SimulatedBadge />}
                {d.iotda_device_id && <Badge tone="info">IoTDA</Badge>}
                {!d.is_active && <Badge tone="neutral">{t("connection.INACTIVE")}</Badge>}
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
                <div>
                  <dt className="text-xs text-ink-subtle">{t("devices.assignedBatch")}</dt>
                  <dd className="font-mono">{d.assigned_batch_code ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-ink-subtle">{t("devices.owner")}</dt>
                  <dd className="truncate">{d.owner_name ?? "—"}</dd>
                </div>
                <div>
                  <dt className="text-xs text-ink-subtle">{t("devices.lastSeen")}</dt>
                  <dd>
                    <FreshnessIndicator at={d.last_seen_at} staleMinutes={30} />
                  </dd>
                </div>
                <div>
                  <dt className="text-xs text-ink-subtle">{t("devices.firmware")}</dt>
                  <dd>{d.firmware_version ?? "—"}</dd>
                </div>
                {d.supports_battery && (
                  <div>
                    <dt className="text-xs text-ink-subtle">{t("devices.battery")}</dt>
                    <dd className="flex items-center gap-1">
                      <Battery className="size-4 text-ink-subtle" aria-hidden />
                      {d.last_battery_pct !== null ? `${d.last_battery_pct}%` : "—"}
                    </dd>
                  </div>
                )}
                <div>
                  <dt className="text-xs text-ink-subtle">{t("devices.signal")}</dt>
                  <dd className="flex items-center gap-1">
                    <Signal className="size-4 text-ink-subtle" aria-hidden />
                    {d.last_rssi_dbm !== null ? `${d.last_rssi_dbm} dBm` : "—"}
                  </dd>
                </div>
              </dl>
              <div className="mt-3">
                <DeviceIndicatorPreview deviceId={d.id} compact />
              </div>
              <div className="mt-4 flex flex-wrap gap-2 border-t border-line pt-3">
                <Button size="sm" variant="secondary" onClick={() => setPairing(d)}>
                  <Link2 aria-hidden />
                  {t("devices.pair")}
                </Button>
                {isAdmin && (
                  <Button
                    size="sm"
                    variant="ghost"
                    loading={rotate.isPending && rotate.variables === d.id}
                    onClick={() => window.confirm(t("devices.rotateConfirm")) && rotate.mutate(d.id)}
                  >
                    <KeyRound aria-hidden />
                    {t("devices.rotate")}
                  </Button>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}
      {isAdmin && (
        <RegisterDialog
          open={registerOpen}
          onOpenChange={setRegisterOpen}
          onCreated={(c) => {
            setCreds(c);
            void qc.invalidateQueries({ queryKey: ["devices"] });
          }}
        />
      )}
      <CredentialsDialog creds={creds} onClose={() => setCreds(null)} />
      <PairDialog device={pairing} onClose={() => setPairing(null)} />
    </>
  );
}
