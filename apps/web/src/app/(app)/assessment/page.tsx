"use client";

import { Suspense } from "react";

import { AssessmentView } from "@/features/assessment/assessment-view";

export default function AssessmentPage() {
  return (
    <Suspense>
      <AssessmentView />
    </Suspense>
  );
}
