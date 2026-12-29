import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

/**
 * tailwind-merge must know the custom type scale from globals.css (@theme --text-*); otherwise it
 * reads `text-caption` as a colour and drops it when a colour such as `text-text-muted` follows.
 */
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      text: ["caption", "table", "body", "lede", "title"],
    },
  },
});

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
