// A sessão fica em um cookie HttpOnly: nenhum token é acessível por JavaScript.
let onUnauthorized = () => {}

export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler
}

async function request(path, { method = 'GET', json, body } = {}) {
  const headers = { 'X-Requested-With': 'fetch' }
  if (json !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api${path}`, {
    method,
    headers,
    credentials: 'same-origin',
    body: json !== undefined ? JSON.stringify(json) : body,
  })
  if (!res.ok) {
    if (res.status === 401) onUnauthorized()
    const err = await res.json().catch(() => ({}))
    throw new Error(typeof err.detail === 'string' ? err.detail : 'Erro ao processar a requisição')
  }
  return res.json()
}

export const login = (email, password) =>
  request('/auth/login', { method: 'POST', json: { email, password } }).then((r) => r.user)
export const logout = () => request('/auth/logout', { method: 'POST' })
export const fetchCurrentUser = () => request('/auth/me').then((r) => r.user)

export const fetchMetrics = () => request('/dashboard/metrics')
export const fetchCostTrend = () => request('/dashboard/cost-trend')
export const fetchUsersByDepartment = () => request('/dashboard/users-by-department')
export const fetchUsersByCostCenter = () => request('/dashboard/users-by-cost-center')
export const fetchActivityTimeline = () => request('/dashboard/activity-timeline')

export const executeQuery = (sql) => request('/queries/execute', { method: 'POST', json: { sql } })

export const chatWithAI = (question) => request('/ai/chat', { method: 'POST', json: { question } })
export const fetchChatHistory = () => request('/ai/history')
export const clearChatHistory = () => request('/ai/history', { method: 'DELETE' })

export function uploadCSV(file) {
  const body = new FormData()
  body.append('file', file)
  return request('/data/upload', { method: 'POST', body })
}
export const fetchAllTables = () => request('/data/tables')
