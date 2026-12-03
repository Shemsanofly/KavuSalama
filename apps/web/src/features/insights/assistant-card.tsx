"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { Bot, Send, ShieldAlert } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api/client";
import { useI18n } from "@/lib/i18n";

type AiStatus = { assistant: { available: boolean; model: string | null } };
type Answer = { answer: string; model: string; guardrail_applied: boolean; question: string };

/** Optional assistant (Huawei ModelArts Studio). Hidden unless configured on the server. */
export function AssistantCard({ batchId }: { batchId: string }) {
  const { t, lang } = useI18n();
  const [question, setQuestion] = useState("");
  const status = useQuery({ queryKey: ["ai-status"], queryFn: () => api.get<AiStatus>("/ai/status"), staleTime: 300_000 });
  const ask = useMutation({
    mutationFn: (q: string | null) => api.post<Answer>(`/batches/${batchId}/assistant`, { question: q, language: lang }),
  });
  if (!status.data?.assistant.available) return null;

  return (
    <Card data-testid="assistant-card">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <span className="flex size-8 items-center justify-center rounded-lg bg-primary-soft text-primary">
            <Bot className="size-4" aria-hidden />
          </span>
          {t("assistant.title")}
        </CardTitle>
        <CardDescription>{t("assistant.subtitle")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-col gap-2 sm:flex-row">
          <Button variant="secondary" onClick={() => ask.mutate(null)} loading={ask.isPending && ask.variables === null}>
            {t("assistant.explain")}
          </Button>
          <form
            className="flex flex-1 gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (question.trim()) ask.mutate(question.trim());
            }}
          >
            <Input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder={t("assistant.placeholder")} maxLength={300} aria-label={t("assistant.ask")} />
            <Button type="submit" size="icon" aria-label={t("assistant.ask")} disabled={!question.trim()} loading={ask.isPending && ask.variables !== null}>
              {!(ask.isPending && ask.variables !== null) && <Send aria-hidden />}
            </Button>
          </form>
        </div>
        {ask.isError && <Callout tone="warning">{t("assistant.unavailable")}</Callout>}
        {ask.data && (
          <div className="space-y-2 rounded-lg border border-line bg-neutral-soft/50 p-3" aria-live="polite">
            <p className="text-xs font-medium text-ink-subtle">{ask.data.question}</p>
            <p className="text-sm leading-relaxed whitespace-pre-wrap">{ask.data.answer}</p>
            {ask.data.guardrail_applied && <Callout tone="info">{t("assistant.guardrail")}</Callout>}
            <p className="flex items-start gap-1.5 text-xs text-ink-subtle">
              <ShieldAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />
              {t("assistant.label")} · {ask.data.model}
            </p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
