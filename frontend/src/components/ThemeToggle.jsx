import React, { useState } from 'react'
import Segmented from './Segmented.jsx'

export default function ThemeToggle() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme || 'light')

  const change = (next) => {
    document.documentElement.dataset.theme = next
    try {
      localStorage.setItem('theme', next)
    } catch {
      // Sem armazenamento, a escolha vale só para esta visita.
    }
    setTheme(next)
  }

  return (
    <Segmented
      label="Tema"
      options={[['light', 'Claro'], ['dark', 'Escuro']]}
      value={theme}
      onChange={change}
    />
  )
}
