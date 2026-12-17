import type { Icon as TablerIcon } from "@tabler/icons-react";

/** Phone first: 24 in the phone bar, 20 for buttons and navigation, 16 beside text, 14 in badges. */
export const ICON_SIZES = { xs: 14, sm: 16, md: 20, lg: 24, xl: 48 } as const;
export type IconSize = keyof typeof ICON_SIZES;

/** The line every icon draws, in screen pixels, whatever its size. */
const LINE_PX = 1.5;
/** Small icons keep a slightly heavier line so their details stay legible next to text. */
const MAX_STROKE = 2.25;

/** Tabler draws on a 24-unit grid, so the stroke that renders LINE_PX shrinks as the icon grows. */
export function strokeFor(px: number): number {
  return Math.round(Math.min(MAX_STROKE, (LINE_PX * 24) / px) * 100) / 100;
}

interface IconProps {
  icon: TablerIcon;
  size?: IconSize;
  /** Only for an icon that stands alone and means something; it is then announced. */
  label?: string;
  /** Inside a `.btn`: takes Tabler's button spacing and the button's icon size. */
  inButton?: boolean;
  className?: string;
}

/** The one way to draw an icon: one family, sized from the scale, hidden unless it is labelled. */
export function Icon({ icon: Glyph, size = "sm", label, inButton = false, className }: IconProps) {
  const px = ICON_SIZES[size];
  const classes = [inButton ? "icon" : "", className].filter(Boolean).join(" ") || undefined;
  return (
    <Glyph
      size={px}
      // Inline, so it wins over Tabler's fixed `.icon { stroke-width: 1.5 }`.
      style={{ strokeWidth: strokeFor(px) }}
      className={classes}
      {...(label
        ? { role: "img", "aria-label": label }
        : { "aria-hidden": true, focusable: "false" })}
    />
  );
}
