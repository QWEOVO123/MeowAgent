try {
  document.documentElement.dataset.theme =
    localStorage.getItem('agent-studio.theme') === 'dark' ? 'dark' : 'light'
} catch {
  document.documentElement.dataset.theme = 'light'
}
