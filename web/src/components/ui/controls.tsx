"use client";

import { Check, ChevronDown, Plus, X } from "lucide-react";
import { Collapsible, Dialog, Select as RSelect, Tabs as RTabs, ToggleGroup, Tooltip } from "radix-ui";
import { useId, useRef, type ReactNode } from "react";

import { cn } from "@/lib/cn";

/* ------------------------------------------------------------------ Select */

export interface Option {
  value: string;
  label: string;
  hint?: string;
  group?: string;
}

export function Select({
  label,
  value,
  onChange,
  options,
  className,
  hideLabel = false,
  disabled,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Option[];
  className?: string;
  hideLabel?: boolean;
  disabled?: boolean;
}) {
  const groups = Array.from(new Set(options.map((o) => o.group ?? "")));
  const current = options.find((o) => o.value === value);
  return (
    <label className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <span className={cn("text-caption font-bold", hideLabel && "sr-only")}>{label}</span>
      <RSelect.Root value={value} onValueChange={onChange} disabled={disabled}>
        <RSelect.Trigger
          aria-label={label}
          className="flex h-9 min-w-0 items-center justify-between gap-2 border-2 border-rule bg-page px-3 text-left text-sm text-text hover:bg-pink-soft disabled:border-grid disabled:text-text-muted"
        >
          <span className="truncate">{current?.label ?? "Select…"}</span>
          <RSelect.Icon>
            <ChevronDown className="size-4 text-text-muted" aria-hidden />
          </RSelect.Icon>
        </RSelect.Trigger>
        <RSelect.Portal>
          <RSelect.Content
            position="popper"
            sideOffset={4}
            className="z-50 max-h-[min(var(--radix-select-content-available-height),26rem)] min-w-(--radix-select-trigger-width) overflow-hidden border-2 border-rule bg-page"
          >
            <RSelect.Viewport className="p-1">
              {groups.map((group) => (
                <RSelect.Group key={group || "all"}>
                  {group ? <RSelect.Label className="px-2.5 pt-3 pb-1 text-sm font-black">{group}</RSelect.Label> : null}
                  {options
                    .filter((o) => (o.group ?? "") === group)
                    .map((o) => (
                      <RSelect.Item
                        key={o.value}
                        value={o.value}
                        className="relative flex cursor-default items-center gap-2 py-1.5 pr-8 pl-2.5 text-sm text-text outline-none select-none data-[highlighted]:bg-pink-soft"
                      >
                        <RSelect.ItemText>{o.label}</RSelect.ItemText>
                        {o.hint ? <span className="ml-auto text-caption text-text-muted">{o.hint}</span> : null}
                        <RSelect.ItemIndicator className="absolute right-2">
                          <Check className="size-4 text-accent" aria-hidden />
                        </RSelect.ItemIndicator>
                      </RSelect.Item>
                    ))}
                </RSelect.Group>
              ))}
            </RSelect.Viewport>
          </RSelect.Content>
        </RSelect.Portal>
      </RSelect.Root>
    </label>
  );
}

/* ------------------------------------------------------------------ Segmented */

export function Segmented({
  label,
  value,
  onChange,
  options,
  hideLabel = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Option[];
  hideLabel?: boolean;
}) {
  const labelId = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <span className={cn("text-caption font-bold", hideLabel && "sr-only")} id={labelId}>
        {label}
      </span>
      <ToggleGroup.Root
        type="single"
        value={value}
        onValueChange={(v) => v && onChange(v)}
        aria-labelledby={labelId}
        className="inline-flex h-9 border-2 border-rule bg-page"
      >
        {options.map((o) => (
          <ToggleGroup.Item
            key={o.value}
            value={o.value}
            title={o.hint}
            className="px-3 text-sm font-bold hover:bg-pink-soft data-[state=on]:bg-ink data-[state=on]:text-on-ink"
          >
            {o.label}
          </ToggleGroup.Item>
        ))}
      </ToggleGroup.Root>
    </div>
  );
}

/* ------------------------------------------------------------------ Text field */

export function TextField({
  label,
  value,
  onChange,
  placeholder,
  maxLength = 120,
  icon,
  className,
  name,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  maxLength?: number;
  icon?: ReactNode;
  className?: string;
  name?: string;
}) {
  return (
    <label className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      <span className="text-caption font-bold">{label}</span>
      <span className="flex h-9 items-center gap-2 border-2 border-rule bg-page px-3 focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-accent">
        {icon}
        <input
          name={name}
          value={value}
          maxLength={maxLength}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          className="w-full min-w-0 bg-transparent text-sm text-text outline-none placeholder:text-text-muted"
        />
      </span>
    </label>
  );
}

/* ------------------------------------------------------------------ Chips (multi-select) */

/** Independent on/off filters; none selected means "no restriction". */
export function Chips({ label, value, onChange, options }: { label: string; value: string[]; onChange: (value: string[]) => void; options: Option[] }) {
  const labelId = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-caption font-bold" id={labelId}>
        {label}
      </span>
      <ToggleGroup.Root type="multiple" value={value} onValueChange={onChange} aria-labelledby={labelId} className="flex flex-wrap gap-1.5">
        {options.map((o) => (
          <ToggleGroup.Item
            key={o.value}
            value={o.value}
            title={o.hint}
            className={cn(
              "group inline-flex h-7 items-center gap-1 border border-rule bg-page px-2 text-[13px]",
              "hover:bg-pink-soft data-[state=on]:bg-ink data-[state=on]:font-bold data-[state=on]:text-on-ink",
            )}
          >
            {/* Same-width icons in both states so toggling never reflows the row. */}
            <Plus className="size-3.5 group-data-[state=on]:hidden" aria-hidden />
            <Check className="hidden size-3.5 group-data-[state=on]:block" aria-hidden />
            {o.label}
          </ToggleGroup.Item>
        ))}
      </ToggleGroup.Root>
    </div>
  );
}

/* ------------------------------------------------------------------ Tabs */

export const Tabs = RTabs.Root;

export function TabList({ tabs, label }: { tabs: { value: string; label: string; count?: number }[]; label: string }) {
  return (
    <RTabs.List aria-label={label} className="flex flex-wrap gap-x-3 shadow-[inset_0_-1px_0_var(--color-rule)] sm:gap-x-6">
      {tabs.map((t) => (
        <RTabs.Trigger
          key={t.value}
          value={t.value}
          className="relative flex items-center gap-2 border-b-[6px] border-transparent pt-1 pb-2 text-sm font-bold whitespace-nowrap sm:text-[17px] hover:text-accent data-[state=active]:border-ink data-[state=active]:font-black"
        >
          {t.label}
          {t.count !== undefined ? <span className="tabular text-caption text-text-muted">{t.count.toLocaleString()}</span> : null}
        </RTabs.Trigger>
      ))}
    </RTabs.List>
  );
}

export const TabPanel = ({ value, children }: { value: string; children: ReactNode }) => (
  <RTabs.Content value={value} className="pt-6 outline-none">
    {children}
  </RTabs.Content>
);

/* ------------------------------------------------------------------ Sheet (side dialog) */

/** Radix returns focus only to a Dialog.Trigger. These dialogs open from table rows and shortcuts, so remember the opener. */
export function useReturnFocus() {
  const opener = useRef<Element | null>(null);
  return {
    onOpenAutoFocus: () => {
      opener.current = document.activeElement;
    },
    onCloseAutoFocus: (e: Event) => {
      e.preventDefault();
      if (opener.current instanceof HTMLElement) opener.current.focus();
    },
  };
}

export function Sheet({
  open,
  onOpenChange,
  title,
  description,
  children,
  width = "max-w-xl",
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
  width?: string;
}) {
  const returnFocus = useReturnFocus();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/40 data-[state=open]:animate-[fade-in_var(--duration-base)_var(--ease-precise)]" />
        <Dialog.Content
          {...returnFocus}
          className={cn(
            "fixed inset-y-0 right-0 z-50 flex w-full flex-col border-l-2 border-ink bg-page outline-none",
            "data-[state=open]:animate-[sheet-in_var(--duration-slow)_var(--ease-precise)]",
            width,
          )}
        >
          <header className="flex items-start justify-between gap-4 border-b-[6px] border-ink bg-page px-6 py-4">
            <div className="min-w-0">
              <Dialog.Title className="text-2xl leading-tight font-black tracking-[-0.02em]">{title}</Dialog.Title>
              {description ? <Dialog.Description className="mt-1 text-sm text-text-muted">{description}</Dialog.Description> : null}
            </div>
            <Dialog.Close className="p-1.5 text-text-muted hover:bg-black/5 hover:text-text" aria-label="Close panel">
              <X className="size-5" aria-hidden />
            </Dialog.Close>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Modal({
  open,
  onOpenChange,
  title,
  description,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
}) {
  const returnFocus = useReturnFocus();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-ink/45" />
        <Dialog.Content {...returnFocus} className="fixed top-[12vh] left-1/2 z-50 w-[min(34rem,calc(100vw-2rem))] -translate-x-1/2 border-2 border-ink bg-page p-6 outline-none">
          <Dialog.Title className="text-2xl font-black tracking-[-0.02em]">{title}</Dialog.Title>
          {description ? <Dialog.Description className="mt-1.5 text-sm text-text-muted">{description}</Dialog.Description> : null}
          <div className="mt-5">{children}</div>
          <Dialog.Close className="absolute top-4 right-4 p-1.5 text-text-muted hover:bg-black/5" aria-label="Close">
            <X className="size-5" aria-hidden />
          </Dialog.Close>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/* ------------------------------------------------------------------ Tooltip */

export function Tip({ content, children }: { content: ReactNode; children: ReactNode }) {
  return (
    <Tooltip.Provider delayDuration={250}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content
            sideOffset={6}
            className="z-50 max-w-72 bg-ink px-2.5 py-1.5 text-caption leading-snug text-on-ink"
          >
            {content}
            <Tooltip.Arrow className="fill-ink" />
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}

/* ------------------------------------------------------------------ Methodology panel */

export function Methodology({ title = "How this works", children }: { title?: string; children: ReactNode }) {
  return (
    <Collapsible.Root className="group border-t border-rule">
      <Collapsible.Trigger className="flex w-full items-center justify-between py-3 text-left font-black hover:text-accent">
        {title}
        <ChevronDown className="size-4 text-text-muted transition-transform duration-(--duration-base) group-data-[state=open]:rotate-180" aria-hidden />
      </Collapsible.Trigger>
      <Collapsible.Content className="max-w-[70ch] pb-4 text-sm leading-relaxed [&_p+p]:mt-2">{children}</Collapsible.Content>
    </Collapsible.Root>
  );
}

/* ------------------------------------------------------------------ Skeleton */

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse bg-grid", className)} />;
}
