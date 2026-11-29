import { Slot } from "@radix-ui/react-slot";
import * as React from "react";
import { LoadingSpinner } from "@/components/ui/LoadingSpinner";
import { cn } from "@/lib/utils";
export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "outline" | "ghost" | "link" | null;
  size?: "default" | "sm" | "icon" | null;
  asChild?: boolean;
  loading?: boolean;
  loadingLabel?: string;
}
export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    {
      children,
      className,
      variant,
      size,
      asChild = false,
      disabled,
      loading = false,
      loadingLabel,
      ...props
    },
    ref,
  ) => {
    const Component = asChild ? Slot : "button";
    return (
      <Component
        ref={ref}
        className={cn(
          "v2-button",
          `v2-button-${variant ?? "default"}`,
          `v2-button-size-${size ?? "default"}`,
          className,
        )}
        aria-busy={loading || undefined}
        disabled={!asChild ? disabled || loading : undefined}
        {...props}
      >
        {loading && <LoadingSpinner size={14} />}
        {loading && loadingLabel ? loadingLabel : children}
      </Component>
    );
  },
);
Button.displayName = "Button";
