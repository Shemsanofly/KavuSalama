import { ApiError, NetworkError } from "@/lib/api/client";

/** Translation key for an auth API error. */
export function authErrorKey(err: unknown): string {
  if (err instanceof NetworkError) return "common.networkError";
  if (err instanceof ApiError) {
    const known = ["invalid_credentials", "account_exists", "account_disabled", "invalid_reset_token", "rate_limited"];
    if (known.includes(err.code)) return `auth.${err.code}`;
  }
  return "common.unknownError";
}
