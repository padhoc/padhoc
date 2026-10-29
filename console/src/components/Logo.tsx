import { cn } from "@/lib/utils";

/**
 * The Padhoc mark: a P set inside a D, drawn as two monoline strokes. Drawn with currentColor
 * so it follows the theme; inline so no asset request is needed. `size` is the height in pixels;
 * the mark is 3:2.
 */
export function Logo({ className, size = 28 }: { className?: string; size?: number }) {
  return (
    <svg
      width={(size * 123) / 82}
      height={size}
      viewBox="0 0 123 82"
      aria-hidden
      className={cn("shrink-0 text-foreground", className)}
      role="img"
    >
      <title>Padhoc</title>
      <g fill="none" stroke="currentColor" strokeWidth="10" strokeLinejoin="miter">
        <path d="M48 77H82A36 36 0 0 0 82 5H5V82" />
        <path d="M29 82V29H82A12 12 0 0 1 82 53H48" />
      </g>
    </svg>
  );
}
