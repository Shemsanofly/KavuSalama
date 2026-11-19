import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, CheckCircle2, Info, OctagonAlert } from "lucide-react";
import * as React from "react";

import { cn } from "@/lib/utils";

const calloutVariants = cva("flex gap-3 rounded-lg border p-3 text-sm [&_svg]:mt-0.5 [&_svg]:size-4 [&_svg]:shrink-0", {
  variants: {
    tone: {
      info: "border-info/25 bg-info-soft text-info-ink",
      warning: "border-warning/30 bg-warning-soft text-warning-ink",
      danger: "border-danger/30 bg-danger-soft text-danger-ink",
      success: "border-primary/25 bg-primary-soft text-primary-dark",
      sim: "border-sim/30 bg-sim-soft text-sim",
    },
  },
  defaultVariants: { tone: "info" },
});

const icons = { info: Info, warning: AlertTriangle, danger: OctagonAlert, success: CheckCircle2, sim: Info };

export function Callout({
  tone = "info",
  title,
  children,
  className,
  role,
  icon,
}: VariantProps<typeof calloutVariants> & {
  title?: React.ReactNode;
  children?: React.ReactNode;
  className?: string;
  role?: string;
  icon?: React.ReactNode;
}) {
  const Icon = icons[tone ?? "info"];
  return (
    <div className={cn(calloutVariants({ tone }), className)} role={role}>
      {icon ?? <Icon aria-hidden />}
      <div className="min-w-0 flex-1 space-y-1">
        {title && <p className="font-semibold">{title}</p>}
        {children && <div className="leading-relaxed">{children}</div>}
      </div>
    </div>
  );
}
