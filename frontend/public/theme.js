// Aplica o tema antes da primeira pintura, para a tela não piscar.
// Fica em arquivo próprio porque a política de segurança proíbe script embutido no HTML.
(function () {
  var saved = null
  try { saved = localStorage.getItem('theme') } catch (e) { /* armazenamento bloqueado */ }
  var dark = window.matchMedia('(prefers-color-scheme: dark)').matches
  document.documentElement.dataset.theme =
    saved === 'light' || saved === 'dark' ? saved : dark ? 'dark' : 'light'
})()
