"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { useI18n } from "@/lib/i18n";
import type { BatchInput } from "./hooks";

const today = () => new Date().toISOString().slice(0, 10);

const schema = z.object({
  harvest_date: z
    .string()
    .min(1, "validation.required")
    .refine((v) => v <= today(), "validation.futureDate"),
  quantity_value: z
    .string()
    .refine((v) => v.trim() === "" || (Number(v) > 0 && Number(v) <= 10_000_000), "validation.number"),
  quantity_unit: z.enum(["KG", "BAGS_100KG"]),
  storage_location: z.string().trim().min(2, "validation.required").max(160),
  notes: z.string().max(2000).optional(),
});
type Values = z.infer<typeof schema>;

export function BatchForm({
  initial,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  initial?: Partial<BatchInput>;
  submitLabel: string;
  onSubmit: (values: BatchInput) => Promise<void>;
  onCancel?: () => void;
}) {
  const { t, tx } = useI18n();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      harvest_date: initial?.harvest_date ?? today(),
      quantity_value: initial?.quantity_value != null ? String(initial.quantity_value) : "",
      quantity_unit: initial?.quantity_unit ?? "BAGS_100KG",
      storage_location: initial?.storage_location ?? "",
      notes: initial?.notes ?? "",
    },
  });
  const { errors, isSubmitting } = form.formState;
  const err = (k: keyof Values) => (errors[k]?.message ? tx(String(errors[k]!.message)) : undefined);

  const submit = form.handleSubmit(async (v) => {
    const parsed = schema.parse(v);
    await onSubmit({
      harvest_date: parsed.harvest_date,
      quantity_value: parsed.quantity_value.trim() === "" ? null : Number(parsed.quantity_value),
      quantity_unit: parsed.quantity_unit,
      storage_location: parsed.storage_location,
      notes: parsed.notes?.trim() ? parsed.notes.trim() : null,
    });
  });

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <Field id="crop" label={t("batches.crop")}>
        <Input value={t("crop.MAIZE")} disabled readOnly />
      </Field>
      <Field id="harvest_date" label={t("batches.harvestDate")} error={err("harvest_date")}>
        <Input type="date" max={today()} {...form.register("harvest_date")} />
      </Field>
      <div className="grid grid-cols-[1fr_auto] gap-3">
        <Field id="quantity_value" label={t("batches.quantity")} optionalLabel={t("common.optional")} error={err("quantity_value")}>
          <Input type="number" inputMode="decimal" min="0" step="any" {...form.register("quantity_value")} />
        </Field>
        <Field id="quantity_unit" label={t("batches.unit")}>
          <Select {...form.register("quantity_unit")}>
            <option value="BAGS_100KG">{t("units.BAGS_100KG")}</option>
            <option value="KG">{t("units.KG")}</option>
          </Select>
        </Field>
      </div>
      <Field id="storage_location" label={t("batches.location")} hint={t("batches.locationHint")} error={err("storage_location")}>
        <Input {...form.register("storage_location")} />
      </Field>
      <Field id="notes" label={t("batches.notes")} optionalLabel={t("common.optional")}>
        <Textarea rows={3} {...form.register("notes")} />
      </Field>
      <div className="flex flex-col-reverse gap-2 pt-2 sm:flex-row sm:justify-end">
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel}>
            {t("common.cancel")}
          </Button>
        )}
        <Button type="submit" loading={isSubmitting}>
          {submitLabel}
        </Button>
      </div>
    </form>
  );
}
