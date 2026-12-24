import React, { useState } from 'react'
import DataTable from './DataTable.jsx'
import Segmented from './Segmented.jsx'

export default function ChartCard({ title, subtitle, legend, columns, rows, wide, children }) {
  const [view, setView] = useState('chart')
  return (
    <section className={wide ? 'panel panel-wide' : 'panel'}>
      <header className="panel-header">
        <div>
          <h2>{title}</h2>
          <p>{subtitle}</p>
        </div>
        <Segmented
          label={`Exibição: ${title}`}
          options={[['chart', 'Gráfico'], ['table', 'Tabela']]}
          value={view}
          onChange={setView}
        />
      </header>
      {view === 'chart' ? (
        <>
          {legend && (
            <ul className="legend">
              {legend.map(([name, color]) => (
                <li key={name}><span className="swatch" style={{ background: color }} />{name}</li>
              ))}
            </ul>
          )}
          {children}
        </>
      ) : (
        <div className="panel-table"><DataTable columns={columns} rows={rows} /></div>
      )}
    </section>
  )
}
