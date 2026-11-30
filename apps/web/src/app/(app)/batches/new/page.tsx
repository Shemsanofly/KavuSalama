"use client";

import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { BackLink, PageHeader } from "@/components/common/states";
import { Callout } from "@/components/ui/callout";
import { Card, CardContent } from "@/components/ui/card";
import { BatchForm } from "@/features/batches/batch-form";
import { useCreateBatch } from "@/features/batches/hooks";
import { ApiError } from "@/lib/api/client";
import { useI18n } from "@/lib/i18n";
import { useSync } from "@/lib/offline/sync-provider";

export default function NewBatchPage() {
  const { t } = useI18n();
  const router = useRouter();
  const create = useCreateBatch();
  const { online } = useSync();

  return (
    <div className="mx-auto max-w-2xl">
      <BackLink href="/batches" label={t("nav.batches")} />
      <PageHeader title={t("batches.newTitle")} />
      {!online && <Callout tone="warning" className="mb-4">{t("offline.banner")}</Callout>}
      <Card>
        <CardContent className="pt-5 sm:pt-5">
          <BatchForm
            submitLabel={t("batches.createSubmit")}
            onCancel={() => router.back()}
            onSubmit={async (values) => {
              try {
                const outcome = await create.mutateAsync(values);
                if (outcome.kind === "queued") {
                  toast.info(t("offline.savedOffline"));
                  router.push("/batches");
                } else {
                  toast.success(t("batches.created"));
                  router.push(`/batches/${outcome.batch.id}`);
                }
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
