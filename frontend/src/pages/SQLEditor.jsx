import React, { useState } from 'react'
import DataTable from '../components/DataTable.jsx'
import { executeQuery } from '../api.js'

const EXAMPLE_QUERIES = [
  {
    label: 'Custos mensais',
    sql: "SELECT STRFTIME(data_parsed, '%Y-%m') as mes, valor_clean as custo_reais\nFROM contract_costs\nWHERE valor_clean > 0\nORDER BY data_parsed",
  },
  {
    label: 'Usuários ativos por departamento',
    sql: "SELECT department, COUNT(*) as total\nFROM dim_users\nWHERE is_active = 'true' AND department != 'N/A'\nGROUP BY department\nORDER BY total DESC",
  },
  {
    label: 'Atividade diária (últimos 30 dias)',
    sql: "SELECT date_parsed, COUNT(*) as eventos, SUM(CAST(viewed_dashboard AS INTEGER)) as dashboards\nFROM user_activity\nGROUP BY date_parsed\nORDER BY date_parsed DESC\nLIMIT 30",
  },
  {
    label: 'Top 10 usuários mais ativos',
    sql: "SELECT metabase_user_id, COUNT(*) as dias_ativos,\n  SUM(CAST(viewed_dashboard AS INTEGER)) as dashboards,\n  SUM(CAST(viewed_card AS INTEGER)) as cards\nFROM user_activity\nGROUP BY metabase_user_id\nORDER BY dias_ativos DESC\nLIMIT 10",
  },
]

export default function SQLEditor() {
  const [sql, setSql] = useState(EXAMPLE_QUERIES[0].sql)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleExecute = async () => {
    if (!sql.trim()) return
    setError('')
    setResult(null)
    setLoading(true)

    try {
      const data = await executeQuery(sql)
      setResult(data)
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const handleKeyDown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault()
      handleExecute()
    }
  }

  return (
    <>
      <header className="page-header">
        <h1>Editor SQL</h1>
        <p>Consultas somente leitura sobre as tabelas disponíveis. Ctrl+Enter executa.</p>
      </header>

      <section className="panel editor">
        <div className="editor-examples">
          <span>Exemplos</span>
          {EXAMPLE_QUERIES.map((q) => (
            <button key={q.label} type="button" className="link" onClick={() => setSql(q.sql)}>{q.label}</button>
          ))}
        </div>
        <textarea
          aria-label="Consulta SQL"
          value={sql}
          onChange={(e) => setSql(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder="SELECT * FROM contract_costs LIMIT 10"
          spellCheck={false}
        />
        <div className="editor-actions">
          <button type="button" className="btn btn-primary" onClick={handleExecute} disabled={loading || !sql.trim()}>
            {loading ? 'Executando' : 'Executar'}
          </button>
          <button type="button" className="btn" onClick={() => { setSql(''); setResult(null); setError('') }}>
            Limpar
          </button>
          {result && (
            <span className="editor-count">
              {result.row_count.toLocaleString('pt-BR')} {result.row_count === 1 ? 'linha' : 'linhas'}
              {result.truncated && ', limite atingido: há mais resultados'}
            </span>
          )}
        </div>
      </section>

      {error && <p className="notice notice-error" role="alert">{error}</p>}
      {result && <div className="results"><DataTable columns={result.columns} rows={result.rows} /></div>}
    </>
  )
}
