import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import { TipLayer } from './components/Tooltip.jsx'
import { GuideHost } from './components/Guide.jsx'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
    <GuideHost />
    <TipLayer />
  </React.StrictMode>
)
