import React, { useState, useRef, useEffect } from 'react'
import DataTable from '../components/DataTable.jsx'
import { chatWithAI, fetchChatHistory, clearChatHistory } from '../api.js'

const SUGGESTIONS = [
  'Quais os 3 departamentos com mais usuários ativos?',
  'Como evoluiu o custo nos últimos 6 meses?',
  'Quantos usuários estão inativos?',
]
const MAX_ROWS = 15

export default function Chat() {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [historyLoaded, setHistoryLoaded] = useState(false)
  const [error, setError] = useState('')
  const listRef = useRef(null)

  useEffect(() => {
    fetchChatHistory()
      .then((res) => setMessages(res.messages))
      .catch((err) => setError(`Não foi possível carregar o histórico: ${err.message}`))
      .finally(() => setHistoryLoaded(true))
  }, [])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight })
  }, [messages, loading])

  const send = async (text) => {
    const question = text.trim()
    if (!question || loading) return
    setInput('')
    setError('')
    setMessages((prev) => [...prev, { role: 'user', content: question }])
    setLoading(true)
    try {
      const { answer, sql, data } = await chatWithAI(question)
      setMessages((prev) => [...prev, { role: 'assistant', content: answer, sql, data }])
    } catch (err) {
      setError(`A pergunta não foi respondida: ${err.message}`)
    } finally {
      setLoading(false)
    }
  }

  const handleClear = async () => {
    setError('')
    try {
      await clearChatHistory()
      setMessages([])
    } catch (err) {
      setError(`Não foi possível limpar o histórico: ${err.message}`)
    }
  }

  if (!historyLoaded) return <div className="loading">Carregando histórico</div>

  return (
    <div className="chat">
      <header className="page-header page-header-row">
        <div>
          <h1>Assistente de dados</h1>
          <p>Pergunte em português. As perguntas e uma amostra dos resultados são enviadas ao Google Gemini; não informe dados pessoais.</p>
        </div>
        {messages.length > 0 && (
          <button type="button" className="btn" onClick={handleClear} disabled={loading}>Limpar histórico</button>
        )}
      </header>

      <div className="chat-messages" ref={listRef} aria-live="polite">
        {messages.length === 0 && (
          <div className="chat-empty">
            <h2>Comece por uma pergunta</h2>
            {SUGGESTIONS.map((s) => (
              <button key={s} type="button" className="suggestion" onClick={() => send(s)}>{s}</button>
            ))}
          </div>
        )}
        {messages.map((m, i) => <Message key={i} message={m} />)}
        {loading && <p className="chat-status">Consultando os dados. Pode levar até 30 segundos.</p>}
      </div>

      {error && <p className="error-msg" role="alert">{error}</p>}
      <form className="chat-input-row" onSubmit={(e) => { e.preventDefault(); send(input) }}>
        <input
          type="text"
          aria-label="Pergunta"
          value={input}
          maxLength={2000}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Escreva sua pergunta"
          disabled={loading}
        />
        <button type="submit" className="btn btn-primary" disabled={loading || !input.trim()}>Enviar</button>
      </form>
    </div>
  )
}

function Message({ message: { role, content, sql, data } }) {
  return (
    <article className={`chat-message ${role}`}>
      <span className="chat-author">{role === 'user' ? 'Você' : 'Assistente'}</span>
      <p>{content}</p>
      {data?.rows?.length > 0 && (
        <>
          <DataTable columns={data.columns} rows={data.rows.slice(0, MAX_ROWS)} />
          {data.rows.length > MAX_ROWS && (
            <p className="table-note">Exibindo {MAX_ROWS} de {data.rows.length} linhas</p>
          )}
        </>
      )}
      {sql && (
        <details>
          <summary>Consulta SQL utilizada</summary>
          <pre>{sql}</pre>
        </details>
      )}
    </article>
  )
}
