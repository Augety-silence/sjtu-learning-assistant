import { type HTMLAttributes, type ReactNode, useId } from "react";
import { cn } from "../lib/utils";

export interface PanelProps extends Omit<HTMLAttributes<HTMLElement>, "title"> {
  title: string;
  description?: string;
  action?: ReactNode;
}

export function Panel({
  title,
  description,
  action,
  children,
  className,
  ...props
}: PanelProps) {
  const id = useId();
  return (
    <section
      className={cn("sjtu-ui-panel", className)}
      aria-labelledby={id}
      {...props}
    >
      <header className="sjtu-ui-panel-header">
        <div>
          <h2 id={id}>{title}</h2>
          {description && <p className="sjtu-ui-hint">{description}</p>}
        </div>
        {action && <div className="sjtu-ui-actions">{action}</div>}
      </header>
      <div className="sjtu-ui-panel-content">{children}</div>
    </section>
  );
}
