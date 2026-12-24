import React from 'react'

const show = (value) => {
  if (value === null || value === undefined || value === '') return '–'
  return String(value).replace(/T00:00:00$/, '')
}

export default function DataTable({ columns, rows }) {
  const numeric = columns.map((_, i) => rows.length > 0 && rows.every((r) => r[i] === null || typeof r[i] === 'number'))
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="table">
        <thead>
          <tr>
            {columns.map((name, i) => (
              <th key={i} scope="col" className={numeric[i] ? 'num' : undefined}>{name}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((cell, j) => (
                <td key={j} className={numeric[j] ? 'num' : undefined}>{show(cell)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
