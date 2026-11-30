import * as React from "react";

import { cn } from "@/lib/utils";

export const inputClass =
  "flex h-11 sm:h-10 w-full rounded-md border border-line-strong bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-subtle disabled:cursor-not-allowed disabled:opacity-60 aria-[invalid=true]:border-danger focus-visible:outline-2 focus-visible:outline-primary";

export const Input = React.forwardRef<HTMLInputElement, React.InputHTMLAttributes<HTMLInputElement>>(
  ({ className, ...props }, ref) => <input ref={ref} className={cn(inputClass, className)} {...props} />,
);
Input.displayName = "Input";

export const Textarea = React.forwardRef<
  HTMLTextAreaElement,
  React.TextareaHTMLAttributes<HTMLTextAreaElement>
>(({ className, ...props }, ref) => (
  <textarea ref={ref} className={cn(inputClass, "min-h-20 h-auto", className)} {...props} />
));
Textarea.displayName = "Textarea";

/** Native select: best accessibility and mobile UX on low-end phones. */
export const Select = React.forwardRef<HTMLSelectElement, React.SelectHTMLAttributes<HTMLSelectElement>>(
  ({ className, children, ...props }, ref) => (
    <select ref={ref} className={cn(inputClass, "pr-8", className)} {...props}>
      {children}
    </select>
  ),
);
Select.displayName = "Select";

/** Input with a leading icon. Props (incl. id / aria-* from <Field>) go to the <input>. */
export const IconInput = React.forwardRef<
  HTMLInputElement,
  React.InputHTMLAttributes<HTMLInputElement> & { icon: React.ReactNode }
>(({ icon, className, ...props }, ref) => (
  <div className="relative">
    <span className="pointer-events-none absolute inset-y-0 left-0 flex w-10 items-center justify-center text-ink-subtle [&_svg]:size-4.5" aria-hidden>
      {icon}
    </span>
    <input ref={ref} className={cn(inputClass, "pl-10", className)} {...props} />
  </div>
));
IconInput.displayName = "IconInput";
