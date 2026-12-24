import React, { useState, useEffect } from 'react'
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import ChartCard from '../components/ChartCard.jsx'
import {
  fetchMetrics, fetchCostTrend, fetchUsersByDepartment,
  fetchActivityTimeline, fetchUsersByCostCenter,
} from '../api.js'

const MONTHS = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
const month = (iso) => `${MONTHS[Number(iso.slice(5, 7)) - 1]}/${iso.slice(2, 4)}`
const int = (v) => Number(v).toLocaleString('pt-BR')
const brl = (v) => Number(v).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
const pct = (part, whole) =>
  whole ? (part / whole).toLocaleString('pt-BR', { style: 'percent', maximumFractionDigits: 0 }) : '–'

const ACCENT = 'var(--series)'
const CONTEXT = 'var(--series-context)'
const axis = { stroke: 'var(--axis)', tick: { fill: 'var(--text-2)', fontSize: 12 }, tickLine: false }

function ChartTooltip({ active, payload, label, format, labelFormat = (v) => v }) {
  if (!active || !payload?.length) return null
  return (
    <div className="tooltip">
      <strong>{labelFormat(label)}</strong>
      {payload.map((p) => (
        <div key={p.dataKey}><span>{p.name}</span><b>{format(p.value)}</b></div>
      ))}
    </div>
  )
}

function Trend({ data, dataKey, name, format, tick, height = 240 }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={data} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--grid)" />
        <XAxis dataKey="month" tickFormatter={month} minTickGap={28} {...axis} />
        <YAxis width={64} tickFormatter={tick} {...axis} axisLine={false} />
        <Tooltip
          content={<ChartTooltip format={format} labelFormat={month} />}
          cursor={{ stroke: 'var(--axis)' }}
        />
        <Line
          dataKey={dataKey} name={name} stroke={ACCENT} strokeWidth={2} dot={false}
          activeDot={{ r: 4, fill: ACCENT, stroke: 'var(--surface)', strokeWidth: 2 }}
          isAnimationActive={false}
        />
      </LineChart>
    </ResponsiveContainer>
  )
}

function Distribution({ data, category, width }) {
  return (
    <ResponsiveContainer width="100%" height={data.length * 30 + 34}>
      <BarChart data={data} layout="vertical" margin={{ top: 0, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid horizontal={false} stroke="var(--grid)" />
        <XAxis type="number" allowDecimals={false} {...axis} axisLine={false} />
        <YAxis type="category" dataKey={category} width={width} interval={0} {...axis} />
        <Tooltip content={<ChartTooltip format={int} />} cursor={{ fill: 'var(--hover)' }} />
        <Bar
          dataKey="active_count" name="Ativos" stackId="u" fill={ACCENT} barSize={14}
          stroke="var(--surface)" strokeWidth={1} isAnimationActive={false}
        />
        <Bar
          dataKey="inactive_count" name="Inativos" stackId="u" fill={CONTEXT} barSize={14}
          stroke="var(--surface)" strokeWidth={1} radius={[0, 4, 4, 0]} isAnimationActive={false}
        />
      </BarChart>
    </ResponsiveContainer>
  )
}

const withInactive = (rows, limit) =>
  rows.slice(0, limit).map((r) => ({ ...r, inactive_count: r.user_count - r.active_count }))

const LEGEND = [['Ativos', ACCENT], ['Inativos', CONTEXT]]

export default function Dashboard() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([
      fetchMetrics(), fetchCostTrend(), fetchUsersByDepartment(),
      fetchUsersByCostCenter(), fetchActivityTimeline(),
    ])
      .then(([metrics, costs, departments, centers, activity]) =>
        setData({
          metrics,
          costs: costs.data,
          departments: withInactive(departments.data, 10),
          centers: withInactive(centers.data, 10),
          activity: activity.data,
        }))
      .catch((err) => setError(err.message))
  }, [])

  if (error) return <p className="notice notice-error" role="alert">Não foi possível carregar o painel: {error}</p>
  if (!data) return <div className="loading">Carregando painel</div>

  const { metrics: m, costs, departments, centers, activity } = data
  const [previous, latest] = costs.slice(-2)
  const change = previous && latest ? latest.cost / previous.cost - 1 : null
  const changeText = change === null
    ? 'Último mês disponível'
    : `${change.toLocaleString('pt-BR', { style: 'percent', signDisplay: 'exceptZero', maximumFractionDigits: 1 })} em relação a ${month(previous.month)}`

  const metrics = [
    [latest ? `Custo em ${month(latest.month)}` : 'Custo mensal', brl(m.current_cost), changeText],
    ['Licenças contratadas', int(m.licenses_contracted), `${pct(m.active_users, m.licenses_contracted)} em uso`],
    ['Usuários ativos', int(m.active_users), `de ${int(m.total_users)} cadastrados`],
    ['Usuários inativos', int(m.idle_users), `${pct(m.idle_users, m.total_users)} dos cadastros`],
  ]
  const distributionRows = (rows, key) =>
    rows.map((r) => [r[key], r.active_count, r.inactive_count, r.user_count])

  return (
    <>
      <header className="page-header">
        <h1>Visão executiva</h1>
        <p>Custos, licenças e adoção da ferramenta de BI. Base demonstrativa, com dados fictícios.</p>
      </header>

      <dl className="metrics">
        {metrics.map(([label, value, note]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd className="metric-value">{value}</dd>
            <dd className="metric-note">{note}</dd>
          </div>
        ))}
      </dl>

      <div className="panels">
        <ChartCard
          wide title="Custo mensal" subtitle="Valor faturado por mês, em reais"
          columns={['Mês', 'Custo']} rows={costs.map((r) => [month(r.month), brl(r.cost)])}
        >
          <Trend data={costs} dataKey="cost" name="Custo" format={brl} tick={int} />
        </ChartCard>
        <ChartCard
          title="Usuários únicos" subtitle="Pessoas com ao menos um acesso no mês"
          columns={['Mês', 'Usuários únicos']} rows={activity.map((r) => [month(r.month), r.unique_users])}
        >
          <Trend data={activity} dataKey="unique_users" name="Usuários" format={int} tick={int} />
        </ChartCard>
        <ChartCard
          title="Volume de uso" subtitle="Dias de acesso somados de todos os usuários, por mês"
          columns={['Mês', 'Acessos']} rows={activity.map((r) => [month(r.month), r.total_events])}
        >
          <Trend data={activity} dataKey="total_events" name="Acessos" format={int} tick={int} />
        </ChartCard>
        <ChartCard
          title="Usuários por departamento" subtitle="Cadastros ativos e inativos" legend={LEGEND}
          columns={['Departamento', 'Ativos', 'Inativos', 'Total']}
          rows={distributionRows(departments, 'department')}
        >
          <Distribution data={departments} category="department" width={104} />
        </ChartCard>
        <ChartCard
          title="Usuários por centro de custo" subtitle="Os 10 maiores, ativos e inativos" legend={LEGEND}
          columns={['Centro de custo', 'Ativos', 'Inativos', 'Total']}
          rows={distributionRows(centers, 'cost_center')}
        >
          <Distribution data={centers} category="cost_center" width={72} />
        </ChartCard>
      </div>
    </>
  )
}
