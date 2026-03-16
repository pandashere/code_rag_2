import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export function LineMetricChart({ data, dataKey = 'value', xKey = 'timestamp', color = '#3b82f6' }: { data: any[]; dataKey?: string; xKey?: string; color?: string }) {
  return (
    <div className="chart-card card">
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={data}>
          <XAxis dataKey={xKey} tick={{ fill: 'currentColor', fontSize: 12 }} tickFormatter={(value) => String(value).slice(11, 16) || String(value).slice(5, 16)} />
          <YAxis tick={{ fill: 'currentColor', fontSize: 12 }} />
          <Tooltip />
          <Line type="monotone" dataKey={dataKey} stroke={color} strokeWidth={2.5} dot={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}
