"use client";

import { useQuery, type QueryKey } from "@tanstack/react-query";

import { ApiError } from "@/lib/api/client";
import { fetchWithCache } from "@/lib/offline/cache";
import { useSession } from "@/lib/session";

/**
 * Query that saves successful responses on this device and falls back to them when the
 * network is unavailable. `cachedAt` is non-null when cached data is being shown.
 */
export function useCachedQuery<T>(
  key: QueryKey,
  path: string | null,
  opts: { refetchInterval?: number | false; enabled?: boolean } = {},
) {
  const { user } = useSession();
  const query = useQuery({
    queryKey: [...key, user?.id],
    queryFn: () => fetchWithCache<T>(user?.id, path as string),
    enabled: Boolean(path && user) && (opts.enabled ?? true),
    refetchInterval: opts.refetchInterval,
    retry: (count, err) => !(err instanceof ApiError) && count < 1,
  });
  return { ...query, data: query.data?.data, cachedAt: query.data?.cachedAt ?? null };
}
