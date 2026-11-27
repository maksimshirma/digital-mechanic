import { expect, test } from 'vitest'
import { scoreValues, trendOf } from './trend.ts'

test.each([
  [[0.2, 0.4, 0.6], 'rising'],
  [[0.8, 0.5, 0.3], 'falling'],
  [[0.5, 0.9, 0.52], 'stable'],
  [[0.5, 0.55], 'insufficient'],
  [[], 'insufficient'],
  [[0.5, 0.45, 0.4, 0.38, 0.36], 'falling'],
])('%j is %s', (values, expected) => {
  expect(trendOf(values)).toBe(expected)
})

test('the step of exactly 0.05 is a trend, a smaller one is stable', () => {
  expect(trendOf([0.5, 0.5, 0.55])).toBe('rising')
  expect(trendOf([0.5, 0.5, 0.54])).toBe('stable')
})

test('points without a score are dropped', () => {
  const point = { session_id: 'DS-1', checked_at: '2026-11-01T00:00:00Z' }
  expect(scoreValues([{ ...point, anomaly_score: 0.1 }, { ...point, anomaly_score: null }])).toEqual([0.1])
})
