import type { ScorePoint } from './api.ts'

export type Trend = 'rising' | 'falling' | 'stable' | 'insufficient'

// Ниже этого изменения score за ряд тенденции нет
export const STABLE_DELTA = 0.05
export const MIN_POINTS = 3

export const scoreValues = (points: ScorePoint[]): number[] =>
  points.flatMap((point) => (point.anomaly_score === null ? [] : [point.anomaly_score]))

// Тенденция по разнице последнего и первого score ряда; меньше трёх точек — тенденции нет
export function trendOf(values: number[]): Trend {
  if (values.length < MIN_POINTS) return 'insufficient'
  const delta = values[values.length - 1] - values[0]
  if (Math.abs(delta) < STABLE_DELTA) return 'stable'
  return delta > 0 ? 'rising' : 'falling'
}
