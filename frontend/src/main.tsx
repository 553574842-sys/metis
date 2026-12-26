import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { applyTheme, resolveInitialTheme } from './theme'
import './styles.css'
import './workspace.css'
import './apple.css'
import './dopamine.css'
import './mono.css'
import './redesign.css'
import './visual.css'
import './pages-visual.css'
import './layout-system.css'
import './skills.css'

applyTheme(resolveInitialTheme())

ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><BrowserRouter><App /></BrowserRouter></React.StrictMode>)
