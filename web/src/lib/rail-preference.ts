"use client";

import { useSyncExternalStore } from "react";

/** Collapsed/expanded rail, remembered per browser. Falls back to memory when storage is blocked. */
const KEY = "hci.rail.collapsed";
const listeners = new Set<() => void>();
let memory: boolean | null = null;

function read(): boolean {
  if (memory !== null) return memory;
  try {
    memory = window.localStorage.getItem(KEY) === "1";
  } catch {
    memory = false; // storage unavailable (private mode): default to expanded
  }
  return memory;
}

function subscribe(onChange: () => void): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key !== KEY) return;
    memory = event.newValue === "1";
    onChange();
  };
  listeners.add(onChange);
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(onChange);
    window.removeEventListener("storage", onStorage);
  };
}

export function setRailCollapsed(collapsed: boolean): void {
  memory = collapsed;
  try {
    window.localStorage.setItem(KEY, collapsed ? "1" : "0");
  } catch {
    // keep the in-memory value only
  }
  listeners.forEach((listener) => listener());
}

/** Server render (and hydration) uses the expanded rail; the stored preference applies right after. */
export function useRailCollapsed(): boolean {
  return useSyncExternalStore(subscribe, read, () => false);
}
