import { cn } from "@/lib/utils";

/** KavuSalama mark: a maize kernel (grain) with a drying-sun arc. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 40 40" className={cn("size-9", className)} aria-hidden>
      <rect width="40" height="40" rx="10" fill="#16803C" />
      <path d="M9 17a11 11 0 0 1 22 0" fill="none" stroke="#FCD34D" strokeWidth="2.6" strokeLinecap="round" />
      <path
        d="M20 13c4.6 0 7.4 4.3 7.4 9.2 0 5.6-3.4 9.8-7.4 9.8s-7.4-4.2-7.4-9.8C12.6 17.3 15.4 13 20 13z"
        fill="#FDE68A"
      />
      <path d="M20 16.5v12.5M16.4 20.5h7.2M16 24.6h8" stroke="#14532D" strokeWidth="1.4" strokeLinecap="round" opacity="0.55" />
    </svg>
  );
}

export function Logo({ className, subtitle }: { className?: string; subtitle?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <LogoMark />
      <div className="leading-tight">
        <p className="text-base font-bold tracking-tight text-primary-dark">KavuSalama</p>
        {subtitle && <p className="text-[11px] text-ink-subtle">{subtitle}</p>}
      </div>
    </div>
  );
}
