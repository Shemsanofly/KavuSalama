"use client";

import { Eye, EyeOff } from "lucide-react";
import * as React from "react";

import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { Input } from "./input";

type Props = Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> & {
  /** Show a hint when Caps Lock is on (default true). */
  capsLockHint?: boolean;
};

/**
 * Password field with a show/hide ("eye") toggle and a Caps Lock warning.
 * Works with react-hook-form `register()` (forwards the ref) and with <Field>, which injects
 * id / aria-* props that are passed straight to the <input>.
 */
export const PasswordInput = React.forwardRef<HTMLInputElement, Props>(
  ({ className, capsLockHint = true, onKeyUp, onKeyDown, onBlur, ...props }, ref) => {
    const { t } = useI18n();
    const [visible, setVisible] = React.useState(false);
    const [capsOn, setCapsOn] = React.useState(false);
    const checkCaps = (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (capsLockHint && typeof e.getModifierState === "function") setCapsOn(e.getModifierState("CapsLock"));
    };
    const hintId = props.id ? `${props.id}-caps` : undefined;

    return (
      <div className="space-y-1">
        <div className="relative">
          <Input
            ref={ref}
            type={visible ? "text" : "password"}
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            className={cn("pr-12", className)}
            onKeyUp={(e) => {
              checkCaps(e);
              onKeyUp?.(e);
            }}
            onKeyDown={(e) => {
              checkCaps(e);
              onKeyDown?.(e);
            }}
            onBlur={(e) => {
              setCapsOn(false);
              onBlur?.(e);
            }}
            {...props}
            aria-describedby={[props["aria-describedby"], capsOn ? hintId : null].filter(Boolean).join(" ") || undefined}
          />
          <button
            type="button"
            onClick={() => setVisible((v) => !v)}
            aria-label={visible ? t("auth.hidePassword") : t("auth.showPassword")}
            title={visible ? t("auth.hidePassword") : t("auth.showPassword")}
            aria-pressed={visible}
            aria-controls={props.id}
            className="absolute inset-y-0 right-0 flex w-12 items-center justify-center rounded-r-md text-ink-subtle transition-colors hover:text-primary-dark focus-visible:text-primary-dark cursor-pointer"
            data-testid="password-toggle"
          >
            {visible ? <EyeOff className="size-5" aria-hidden /> : <Eye className="size-5" aria-hidden />}
          </button>
        </div>
        {capsOn && (
          <p id={hintId} role="status" className="text-xs font-medium text-warning-ink">
            {t("auth.capsLock")}
          </p>
        )}
      </div>
    );
  },
);
PasswordInput.displayName = "PasswordInput";
