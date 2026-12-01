export type BarBox = { width: number; height: number; gap: number };
export type BarRect = { x: number; y: number; width: number; height: number };

export type BarGeometry = {
  /** One rectangle per value; null where the value is missing (never drawn as zero). */
  bars: (BarRect | null)[];
  /** Vertical position of zero. Negative values hang below it. */
  baseline: number;
  /** The bar index under a horizontal position, clamped to the series. */
  indexAt: (position: number) => number;
};

/** Geometry for a bar chart of `values`; the scale always includes zero. */
export function barGeometry(
  values: (number | null)[],
  { width, height, gap }: BarBox,
): BarGeometry {
  const present = values.filter((v): v is number => v !== null);
  const max = Math.max(0, ...present);
  const min = Math.min(0, ...present);
  const span = max - min || 1;
  const slot = values.length > 0 ? width / values.length : 0;
  const barWidth = Math.max(1, slot - gap);
  const y = (value: number) => ((max - value) / span) * height;
  const baseline = y(0);
  const bars = values.map((value, i) => {
    if (value === null || width <= 0 || height <= 0) return null;
    const top = Math.min(y(value), baseline);
    return {
      x: i * slot + (slot - barWidth) / 2,
      y: top,
      width: barWidth,
      height: Math.abs(y(value) - baseline),
    };
  });
  const indexAt = (position: number) =>
    slot > 0 ? Math.min(values.length - 1, Math.max(0, Math.floor(position / slot))) : 0;
  return { bars, baseline, indexAt };
}
