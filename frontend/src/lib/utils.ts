import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

/** Custom type-scale sizes from `index.css`. Without them tailwind-merge reads `text-label-lg` as a color. */
export const TEXT_SIZES = [
  "display-lg",
  "display-lg-mobile",
  "headline-lg",
  "headline-md",
  "title-lg",
  "title-md",
  "body-lg",
  "body-md",
  "label-lg",
  "label-md",
  "label-sm",
  "mono-md",
] as const;

const twMerge = extendTailwindMerge({
  extend: {
    classGroups: {
      "font-size": [{ text: [...TEXT_SIZES] }],
      shadow: [{ shadow: ["card", "raised"] }],
    },
  },
});

/** The one class-name helper for the app (design decision U-6). */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
