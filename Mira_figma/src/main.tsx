import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App'
import './index.css'

const root = ReactDOM.createRoot(document.getElementById('root')!)

// Developer-only expression preview: exists only under `vite dev` (import.meta.env.DEV is false in builds,
// so this branch and DevExpressions.tsx are removed from production bundles).
if (import.meta.env.DEV && new URLSearchParams(location.search).get('dev') === 'expressions') {
  import('./DevExpressions').then(({ default: DevExpressions }) => root.render(<DevExpressions />))
} else {
  root.render(
    <React.StrictMode>
      <App />
    </React.StrictMode>,
  )
}
