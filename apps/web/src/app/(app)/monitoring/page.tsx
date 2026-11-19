"use client";

import { Suspense } from "react";

import { MonitoringView } from "@/features/monitoring/monitoring-view";

export default function MonitoringPage() {
  return (
    <Suspense>
      <MonitoringView />
    </Suspense>
  );
}
