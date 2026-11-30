export type ChartBox = { width: number; height: number; padding: number };

export type ChartGeometry = {
  /** SVG path for the line; empty when there is nothing to draw. */
  path: string;
  /** Horizontal position of the value at `index` in the original series. */
  x: (index: number) => number;
  /** Vertical position of a value (higher values are nearer the top). */
  y: (value: number) => number;
  /** The series index nearest to a horizontal position, clamped to the series. */
  indexAt: (position: number) => number;
};

/**
 * Geometry for a line chart of `values`, scaled to fill the box.
 * Long series are drawn with about one point per pixel (always keeping the last value);
 * positions refer to the original series so hover lookups stay exact.
 */
export function chartGeometry(
  values: number[],
  { width, height, padding }: ChartBox,
): ChartGeometry {
  const last = values.length - 1;
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
  const x = (index: number) => (last > 0 ? (index / last) * width : 0);
  const y = (value: number) => padding + (1 - (value - min) / span) * (height - padding * 2);
  const indexAt = (position: number) =>
    last > 0 ? Math.min(last, Math.max(0, Math.round((position / width) * last))) : 0;

  if (values.length < 2 || width <= 0 || height <= 0) return { path: '', x, y, indexAt };

  const step = Math.max(1, Math.floor(values.length / width));
  const indices = values.map((_, i) => i).filter((i) => i % step === 0);
  if (indices[indices.length - 1] !== last) indices.push(last);

  const path = indices
    .map((i, n) => `${n === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(values[i]).toFixed(1)}`)
    .join(' ');
  return { path, x, y, indexAt };
}

/** Percent change from the first to the last value, or null when it cannot be computed. */
export function rangeChangePct(values: number[]): number | null {
  if (values.length < 2 || values[0] <= 0) return null;
  return (values[values.length - 1] / values[0] - 1) * 100;
}
