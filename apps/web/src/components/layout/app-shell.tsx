"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Bell,
  ClipboardCheck,
  ClipboardList,
  Cpu,
  FileBarChart,
  Gauge,
  LayoutDashboard,
  LogOut,
  Menu,
  ScrollText,
  Settings,
  SlidersHorizontal,
  Users,
  Wheat,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Logo } from "@/components/common/logo";
import { LoadingBlock } from "@/components/common/states";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { api } from "@/lib/api/client";
import type { Lang, Page, Alert, Role } from "@/lib/api/types";
import { useI18n, type TKey } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { OfflineBanner, SyncIndicator } from "./sync-indicator";

/** `mobile`: show in the phone bottom bar (true = every role in `roles`, or only the listed roles).
 *  `lowerFor`: for these roles the item sits in a separate group at the bottom of the menu. */
type NavItem = {
  href: string;
  label: TKey;
  icon: typeof Gauge;
  roles: Role[];
  mobile?: boolean | Role[];
  mobileLabel?: TKey;
  lowerFor?: Role[];
};

const NAV: NavItem[] = [
  { href: "/dashboard", label: "nav.dashboard", icon: LayoutDashboard, roles: ["FARMER", "ADMIN", "OFFICER"], mobile: true },
  { href: "/batches", label: "nav.batches", icon: Wheat, roles: ["FARMER", "OFFICER", "ADMIN"], mobile: true },
  { href: "/assessment", label: "nav.assessment", icon: ClipboardCheck, roles: ["FARMER", "ADMIN"], mobile: true, mobileLabel: "nav.assessmentShort" },
  { href: "/monitoring", label: "nav.monitoring", icon: Gauge, roles: ["FARMER", "OFFICER", "ADMIN"], mobile: ["OFFICER"] },
  { href: "/alerts", label: "nav.alerts", icon: Bell, roles: ["FARMER", "OFFICER", "ADMIN"], mobile: true },
  { href: "/reports", label: "nav.reports", icon: FileBarChart, roles: ["FARMER", "OFFICER", "ADMIN"] },
  { href: "/devices", label: "nav.devices", icon: Cpu, roles: ["FARMER", "ADMIN"], lowerFor: ["FARMER"] },
  { href: "/settings", label: "nav.settings", icon: Settings, roles: ["FARMER", "OFFICER", "ADMIN"] },
];

const ADMIN_NAV: NavItem[] = [
  { href: "/admin/users", label: "nav.users", icon: Users, roles: ["ADMIN"] },
  { href: "/admin/criteria", label: "nav.criteria", icon: SlidersHorizontal, roles: ["ADMIN"] },
  { href: "/admin/audit", label: "nav.audit", icon: ScrollText, roles: ["ADMIN"] },
];

function useActiveAlertCount(enabled: boolean) {
  return useQuery({
    queryKey: ["alerts-count"],
    queryFn: () => api.get<Page<Alert>>("/alerts?state=active&limit=1"),
    enabled,
    refetchInterval: 60_000,
    select: (d) => d.total,
    retry: false,
  });
}

function isActive(pathname: string, href: string) {
  return pathname === href || pathname.startsWith(`${href}/`);
}

function LanguageSwitch() {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="flex rounded-md border border-line bg-surface p-0.5 text-xs" role="group" aria-label={t("common.language")}>
      {(["sw", "en"] as Lang[]).map((l) => (
        <button
          key={l}
          type="button"
          onClick={() => setLang(l)}
          aria-pressed={lang === l}
          className={cn(
            "rounded px-2 py-1 font-semibold cursor-pointer",
            lang === l ? "bg-primary text-white" : "text-ink-muted hover:text-ink",
          )}
        >
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

function NavLinks({ items, pathname, alertCount, onNavigate }: { items: NavItem[]; pathname: string; alertCount?: number; onNavigate?: () => void }) {
  const { t } = useI18n();
  return (
    <ul className="space-y-0.5">
      {items.map((item) => {
        const active = isActive(pathname, item.href);
        const Icon = item.icon;
        return (
          <li key={item.href}>
            <Link
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                active ? "bg-primary-soft text-primary-dark" : "text-ink-muted hover:bg-neutral-soft hover:text-ink",
              )}
            >
              <Icon className={cn("size-4.5", active ? "text-primary" : "")} aria-hidden />
              <span className="flex-1">{t(item.label)}</span>
              {item.href === "/alerts" && alertCount ? (
                <span className="rounded-full bg-danger px-1.5 text-xs font-bold text-white" aria-label={`${alertCount}`}>
                  {alertCount}
                </span>
              ) : null}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function SidebarContent({ onNavigate, alertCount }: { onNavigate?: () => void; alertCount?: number }) {
  const { user, logout } = useSession();
  const { t, tx } = useI18n();
  const pathname = usePathname();
  if (!user) return null;
  const visible = NAV.filter((n) => n.roles.includes(user.role));
  const items = visible.filter((n) => !n.lowerFor?.includes(user.role));
  const lower = visible.filter((n) => n.lowerFor?.includes(user.role));
  const admin = ADMIN_NAV.filter((n) => n.roles.includes(user.role));
  return (
    <div className="flex h-full flex-col">
      <div className="px-4 py-4">
        <Logo subtitle={t("common.tagline")} />
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3" aria-label={t("nav.menu")}>
        <NavLinks items={items} pathname={pathname} alertCount={alertCount} onNavigate={onNavigate} />
        {admin.length > 0 && (
          <div>
            <p className="mb-1 px-3 text-[11px] font-semibold tracking-wider text-ink-subtle uppercase">{t("nav.admin")}</p>
            <NavLinks items={admin} pathname={pathname} onNavigate={onNavigate} />
          </div>
        )}
        {lower.length > 0 && (
          <div className="border-t border-line pt-3">
            <NavLinks items={lower} pathname={pathname} onNavigate={onNavigate} />
          </div>
        )}
      </nav>
      <div className="space-y-3 border-t border-line p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <LanguageSwitch />
          <SyncIndicator />
        </div>
        <div className="flex items-center gap-3">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary-dark text-sm font-bold text-white" aria-hidden>
            {user.full_name.slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{user.full_name}</p>
            <p className="text-xs text-ink-subtle">{tx(`roles.${user.role}`)}</p>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            className="rounded-md p-2 text-ink-muted hover:bg-neutral-soft hover:text-ink cursor-pointer"
            aria-label={t("nav.logout")}
            title={t("nav.logout")}
          >
            <LogOut className="size-4" aria-hidden />
          </button>
        </div>
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, status } = useSession();
  const { t } = useI18n();
  const pathname = usePathname();
  const router = useRouter();
  const [menuOpen, setMenuOpen] = useState(false);
  const { data: alertCount } = useActiveAlertCount(status === "authenticated");

  useEffect(() => {
    if (status === "unauthenticated") {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [status, router, pathname]);

  // Ask the service worker to keep the main screens available offline.
  useEffect(() => {
    if (status !== "authenticated" || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.ready
      .then((reg) =>
        reg.active?.postMessage({
          type: "WARM",
          urls: ["/dashboard", "/batches", "/batches/new", "/monitoring", "/alerts", "/reports", "/settings"],
        }),
      )
      .catch(() => undefined);
  }, [status]);

  if (status !== "authenticated" || !user) {
    return (
      <div className="mx-auto max-w-md p-8">
        <LoadingBlock rows={3} />
      </div>
    );
  }

  // 4 shortcuts + "More" on phones: farmers get "Measure", officers get Monitoring.
  const mobileItems = NAV.filter(
    (n) => n.roles.includes(user.role) && (n.mobile === true || (Array.isArray(n.mobile) && n.mobile.includes(user.role))),
  );

  return (
    <div className="min-h-dvh lg:pl-64">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-surface focus:p-2">
        {t("common.skipToContent")}
      </a>
      {/* Desktop sidebar */}
      <aside className="no-print fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-line bg-surface lg:block">
        <SidebarContent alertCount={alertCount} />
      </aside>

      {/* Mobile top bar */}
      <header className="no-print sticky top-0 z-20 flex items-center justify-between gap-2 border-b border-line bg-surface/95 px-4 py-2.5 backdrop-blur lg:hidden">
        <Logo />
        <div className="flex items-center gap-2">
          <SyncIndicator />
          <button
            type="button"
            onClick={() => setMenuOpen(true)}
            className="rounded-md p-2 text-ink hover:bg-neutral-soft cursor-pointer"
            aria-label={t("nav.openMenu")}
          >
            <Menu className="size-5" aria-hidden />
          </button>
        </div>
      </header>
      <Dialog open={menuOpen} onOpenChange={setMenuOpen}>
        <DialogContent className="h-[85dvh] p-0 sm:h-auto sm:max-h-[90dvh]" closeLabel={t("nav.closeMenu")}>
          <DialogTitle className="sr-only">{t("nav.menu")}</DialogTitle>
          <SidebarContent onNavigate={() => setMenuOpen(false)} alertCount={alertCount} />
        </DialogContent>
      </Dialog>

      <OfflineBanner />
      <main id="main" className="mx-auto w-full max-w-7xl px-4 pt-5 pb-28 sm:px-6 lg:px-8 lg:pb-10">
        {children}
      </main>

      {/* Mobile bottom navigation */}
      <nav
        className="no-print fixed inset-x-0 bottom-0 z-20 grid border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] lg:hidden"
        style={{ gridTemplateColumns: `repeat(${mobileItems.length + 1}, minmax(0, 1fr))` }}
        aria-label={t("nav.menu")}
      >
        {mobileItems.map((item) => {
          const active = isActive(pathname, item.href);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? "page" : undefined}
              className={cn("relative flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium", active ? "text-primary" : "text-ink-subtle")}
            >
              <Icon className="size-5" aria-hidden />
              <span className="max-w-full truncate px-1">{t(item.mobileLabel ?? item.label)}</span>
              {item.href === "/alerts" && alertCount ? (
                <span className="absolute top-1 right-[calc(50%-18px)] rounded-full bg-danger px-1 text-[10px] font-bold text-white">{alertCount}</span>
              ) : null}
            </Link>
          );
        })}
        <button type="button" onClick={() => setMenuOpen(true)} className="flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium text-ink-subtle cursor-pointer">
          <ClipboardList className="size-5" aria-hidden />
          {t("nav.more")}
        </button>
      </nav>
    </div>
  );
}
