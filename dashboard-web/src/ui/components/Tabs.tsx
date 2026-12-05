import * as TabsPrimitive from "@radix-ui/react-tabs";
import * as React from "react";
import { cn } from "../lib/utils";

/** Active tab value, mirrored so triggers know where the sliding rectangle lives. */
const TabsValueContext = React.createContext<string | undefined>(undefined);
const TabsIndicatorContext = React.createContext(false);
export const Tabs = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.Root>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.Root>
>(({ value, defaultValue, onValueChange, ...props }, ref) => {
  const [uncontrolled, setUncontrolled] = React.useState(defaultValue);
  return (
    <TabsValueContext.Provider value={value ?? uncontrolled}>
      <TabsPrimitive.Root
        ref={ref}
        value={value}
        defaultValue={defaultValue}
        onValueChange={(next) => {
          setUncontrolled(next);
          onValueChange?.(next);
        }}
        {...props}
      />
    </TabsValueContext.Provider>
  );
});
Tabs.displayName = TabsPrimitive.Root.displayName;
export const TabsContent = TabsPrimitive.Content;
export const TabsList = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.List>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.List> & {
    /** Opt-in: one rectangle glides to the active trigger instead of switching backgrounds. */
    indicator?: boolean;
    /** Corner radius of the sliding rectangle (match the trigger radius). */
    indicatorRadius?: number;
  }
>(
  (
    {
      className,
      children,
      indicator = false,
      indicatorRadius: _indicatorRadius,
      ...props
    },
    ref,
  ) => {
    return (
      <TabsIndicatorContext.Provider value={indicator}>
        <TabsPrimitive.List
          ref={ref}
          className={cn("v2-tabs", false, className)}
          {...props}
        >
          {children}
        </TabsPrimitive.List>
      </TabsIndicatorContext.Provider>
    );
  },
);
TabsList.displayName = TabsPrimitive.List.displayName;
export const TabsTrigger = React.forwardRef<
  React.ElementRef<typeof TabsPrimitive.Trigger>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger>
>(({ className, children, value, ...props }, ref) => {
  const indicator = React.useContext(TabsIndicatorContext);
  const active = React.useContext(TabsValueContext) === value;
  return (
    <TabsPrimitive.Trigger
      ref={ref}
      value={value}
      className={cn(
        "v2-tab",
        indicator && "selection-host tabs-sliding-trigger",
        indicator && active && "selection-active",
        className,
      )}
      {...props}
    >
      {indicator ? (
        <span className="selection-label">{children}</span>
      ) : (
        children
      )}
    </TabsPrimitive.Trigger>
  );
});
TabsTrigger.displayName = TabsPrimitive.Trigger.displayName;
