"use client";

import { ErrorState } from "@/components/common/states";
import { ApiError } from "@/lib/api/client";
import { useSession } from "@/lib/session";

/** UI guard only; every admin endpoint is also enforced by the API. */
export default function AdminLayout({ children }: { children: React.ReactNode }) {
  const { user } = useSession();
  if (user?.role !== "ADMIN") return <ErrorState error={new ApiError(403, "forbidden", "")} />;
  return <>{children}</>;
}
