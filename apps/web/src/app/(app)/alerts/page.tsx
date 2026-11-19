"use client";

import { Suspense } from "react";

import { AlertsView } from "@/features/alerts/alerts-view";

export default function AlertsPage() {
  return (
    <Suspense>
      <AlertsView />
    </Suspense>
  );
}
