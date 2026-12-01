import type { ChartBox } from '@/features/market/chart';
import type { Band } from '@/services/forecast';

export type FanGeometry = {
  /** Filled area between the 5th and 95th percentiles. */
  outer: string;
  /** Filled area between the 25th and 75th percentiles. */
  inner: string;
  /** Line through the median. */
  median: string;
  x: (day: number) => number;
  y: (value: number) => number;
  /** Day (0 = today) nearest to a horizontal position. */
  dayAt: (position: number) => number;
};

/**
 * Geometry for a fan chart that starts at today's price (day 0) and widens over the bands.
 * The vertical scale covers today's price and every band.
 */
export function fanGeometry(price: number, bands: Band[], box: ChartBox): FanGeometry {
  const { width, height, padding } = box;
  const days = bands.length;
  const series = (key: keyof Band) => [price, ...bands.map((b) => Number(b[key]))];
  const p5 = series('p5');
  const p25 = series('p25');
  const p50 = series('p50');
  const p75 = series('p75');
  const p95 = series('p95');
  const min = Math.min(...p5);
  const span = Math.max(...p95) - min || 1;

  const x = (day: number) => (days > 0 ? (day / days) * width : 0);
  const y = (value: number) => padding + (1 - (value - min) / span) * (height - padding * 2);
  const dayAt = (position: number) =>
    days > 0 ? Math.min(days, Math.max(0, Math.round((position / width) * days))) : 0;
  const point = (day: number, value: number) => `${x(day).toFixed(1)},${y(value).toFixed(1)}`;
  const line = (values: number[]) =>
    values.map((v, day) => `${day === 0 ? 'M' : 'L'}${point(day, v)}`).join(' ');
  const area = (low: number[], high: number[]) =>
    `${line(low)} ${high
      .map((v, day) => `L${point(day, v)}`)
      .reverse()
      .join(' ')} Z`;

  if (days === 0 || width <= 0) return { outer: '', inner: '', median: '', x, y, dayAt };
  return { outer: area(p5, p95), inner: area(p25, p75), median: line(p50), x, y, dayAt };
}
