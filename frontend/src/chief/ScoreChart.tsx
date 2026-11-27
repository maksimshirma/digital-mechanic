import { Box, Typography } from '@mui/material'
import { useTranslation } from 'react-i18next'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { ScorePoint } from './api.ts'
import { MIN_POINTS, scoreValues, trendOf } from './trend.ts'

type Props = { points: ScorePoint[] }

const shortDate = (iso: string) => new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })

// График anomaly_score по последним проверкам; линия тренда — от трёх точек, иначе только точки
export function ScoreChart({ points }: Props) {
  const { t } = useTranslation()
  const rows = points.flatMap((point) =>
    point.anomaly_score === null ? [] : [{ date: shortDate(point.checked_at), score: point.anomaly_score }],
  )
  const trend = trendOf(scoreValues(points))
  const line = rows.length >= MIN_POINTS
  const label = t('chief.trend.chartLabel', { values: rows.map((row) => row.score.toFixed(2)).join(', ') })

  return (
    <Box>
      <Box
        role="img"
        aria-label={label}
        data-testid="score-chart"
        data-line={line}
        sx={{ width: '100%', height: 220, minWidth: 0 }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis dataKey="date" />
            <YAxis domain={[0, 1]} />
            <Tooltip />
            <Line
              type="monotone"
              dataKey="score"
              stroke={line ? '#1f3a5f' : 'none'}
              strokeWidth={2}
              dot={{ r: 4, fill: '#1f3a5f' }}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </Box>
      <Typography color="text.secondary">{t(`chief.trend.${trend}`)}</Typography>
    </Box>
  )
}
