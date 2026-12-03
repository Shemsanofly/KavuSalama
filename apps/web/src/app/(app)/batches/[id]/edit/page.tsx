"use client";

import { useParams, useRouter } from "next/navigation";
import { toast } from "sonner";

import { BackLink, ErrorState, LoadingBlock, PageHeader } from "@/components/common/states";
import { Card, CardContent } from "@/components/ui/card";
import { BatchForm } from "@/features/batches/batch-form";
import { useBatch, useUpdateBatch } from "@/features/batches/hooks";
import { ApiError } from "@/lib/api/client";
import { useI18n } from "@/lib/i18n";
import { num } from "@/lib/utils";

export default function EditBatchPage() {
  const { id } = useParams<{ id: string }>();
  const { t } = useI18n();
  const router = useRouter();
  const { data: batch, error, isLoading, refetch } = useBatch(id);
  const update = useUpdateBatch(id, { label: batch?.batch_code });

  if (isLoading) return <LoadingBlock rows={4} />;
  if (error || !batch) return <ErrorState error={error} onRetry={() => void refetch()} />;
  if (!batch.can_edit) return <ErrorState error={new ApiError(403, "forbidden", "")} />;

  return (
    <div className="mx-auto max-w-2xl">
      <BackLink href={`/batches/${id}`} label={batch.batch_code} />
      <PageHeader title={t("batches.editTitle", { code: batch.batch_code })} />
      <Card>
        <CardContent className="pt-5 sm:pt-5">
          <BatchForm
            initial={{
              harvest_date: batch.harvest_date,
              quantity_value: num(batch.quantity_value),
              quantity_unit: batch.quantity_unit,
              storage_location: batch.storage_location,
              notes: batch.notes,
            }}
            submitLabel={t("batches.updateSubmit")}
            onCancel={() => router.back()}
            onSubmit={async (values) => {
              try {
                const outcome = await update.mutateAsync({ ...values, expected_updated_at: batch.updated_at });
                toast[outcome.kind === "queued" ? "info" : "success"](
                  outcome.kind === "queued" ? t("offline.savedOffline") : t("batches.updated"),
                );
                router.push(`/batches/${id}`);
              } catch (err) {
                toast.error(err instanceof ApiError ? err.message : t("common.unknownError"));
              }
            }}
          />
        </CardContent>
      </Card>
    </div>
  );
}
