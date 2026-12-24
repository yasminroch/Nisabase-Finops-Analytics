import React, { useState, useEffect } from 'react'
import Login from './pages/Login.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Chat from './pages/Chat.jsx'
import SQLEditor from './pages/SQLEditor.jsx'
import DataUpload from './pages/DataUpload.jsx'
import Brand from './components/Brand.jsx'
import ThemeToggle from './components/ThemeToggle.jsx'
import { fetchCurrentUser, logout, setUnauthorizedHandler } from './api.js'

const SECTIONS = [
  ['Análise', [['dashboard', 'Visão executiva'], ['chat', 'Assistente de dados'], ['sql', 'Editor SQL']]],
  ['Dados', [['data', 'Fontes de dados']]],
]

function App() {
  const [page, setPage] = useState('dashboard')
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(true)
  const [logoutError, setLogoutError] = useState('')

  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null))
    fetchCurrentUser()
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setChecking(false))
  }, [])

  if (checking) return <div className="loading">Carregando</div>
  if (!user) return <Login onLogin={setUser} />

  const handleLogout = async () => {
    setLogoutError('')
    try {
      await logout()
      setUser(null)
    } catch (err) {
      setLogoutError(`Não foi possível sair: ${err.message}`)
    }
  }

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <Brand />
        <nav className="sidebar-nav" aria-label="Principal">
          {SECTIONS.map(([section, items]) => (
            <div key={section} className="nav-section">
              <span className="nav-title">{section}</span>
              {items.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-current={page === key ? 'page' : undefined}
                  onClick={() => setPage(key)}
                >
                  {label}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-footer">
          <ThemeToggle />
          <div className="account">
            <div>
              <span className="account-name">{user.name}</span>
              <span className="account-email" title={user.email}>{user.email}</span>
            </div>
            <button type="button" className="link" onClick={handleLogout}>Sair</button>
          </div>
          {logoutError && <p className="error-msg" role="alert">{logoutError}</p>}
        </div>
      </aside>

      <main className="main-content">
        {page === 'dashboard' && <Dashboard />}
        {page === 'chat' && <Chat />}
        {page === 'sql' && <SQLEditor />}
        {page === 'data' && <DataUpload canUpload={user.role === 'admin'} />}
      </main>
    </div>
  )
}

export default App
