import React, { useState, useEffect } from 'react'
import { uploadCSV, fetchAllTables } from '../api.js'

export default function DataUpload({ canUpload }) {
  const [tables, setTables] = useState([])
  const [uploading, setUploading] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')

  const loadTables = () =>
    fetchAllTables()
      .then((res) => setTables(res.tables))
      .catch((err) => setError(`Não foi possível listar as tabelas: ${err.message}`))

  useEffect(() => { loadTables() }, [])

  const handleUpload = async (e) => {
    const file = e.target.files[0]
    if (!file) return
    setError('')
    setResult(null)
    setUploading(true)
    try {
      setResult(await uploadCSV(file))
      await loadTables()
    } catch (err) {
      setError(err.message)
    } finally {
      setUploading(false)
      e.target.value = ''
    }
  }

  return (
    <>
      <header className="page-header">
        <h1>Fontes de dados</h1>
        <p>Tabelas disponíveis no assistente e no editor SQL.</p>
      </header>

      <section className="panel upload">
        <div>
          <h2>Adicionar arquivo CSV</h2>
          <p>
            {canUpload
              ? 'Até 5 MB. O arquivo fica disponível até a próxima reinicialização do servidor.'
              : 'Somente administradores podem enviar arquivos.'}
          </p>
        </div>
        {canUpload && (
          <label className={uploading ? 'btn btn-primary file disabled' : 'btn btn-primary file'}>
            {uploading ? 'Enviando' : 'Selecionar arquivo'}
            <input type="file" accept=".csv" onChange={handleUpload} disabled={uploading} />
          </label>
        )}
      </section>

      {result && (
        <p className="notice" role="status">
          Arquivo carregado na tabela <code>{result.table_name}</code>, com{' '}
          {result.row_count.toLocaleString('pt-BR')} {result.row_count === 1 ? 'linha' : 'linhas'} e {result.columns.length}{' '}
          {result.columns.length === 1 ? 'coluna' : 'colunas'}.
        </p>
      )}
      {error && <p className="notice notice-error" role="alert">{error}</p>}

      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr><th scope="col">Tabela</th><th scope="col">Origem</th><th scope="col" className="num">Linhas</th></tr>
          </thead>
          <tbody>
            {tables.map((t) => (
              <tr key={t.name}>
                <td><code>{t.name}</code></td>
                <td>{t.name.startsWith('up_') ? 'Arquivo enviado' : 'Base da plataforma'}</td>
                <td className="num">{t.row_count.toLocaleString('pt-BR')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
