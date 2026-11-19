import { NextResponse, type NextRequest } from "next/server";

/**
 * Cheap edge check: app pages require the session cookie to be present. The API remains the
 * authority (it validates the token and permissions on every request).
 */
const PROTECTED = ["/dashboard", "/batches", "/monitoring", "/alerts", "/reports", "/devices", "/settings", "/admin"];

export function middleware(req: NextRequest) {
  const { pathname, search } = req.nextUrl;
  if (PROTECTED.some((p) => pathname === p || pathname.startsWith(`${p}/`)) && !req.cookies.has("ks_access")) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = `?next=${encodeURIComponent(pathname + search)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|_next|icons|sw.js|manifest.webmanifest|offline|favicon.ico).*)"],
};
