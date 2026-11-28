import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// The Quot ERP design typeface, self-hosted (no CDN request).
import '@fontsource-variable/geist'
import './index.css'
// Carries the design's form-control look to controls a page styles inline.
import './styles/forms.css'
import './styles/responsive.css'
import './styles/mobile-fixes.css'
// Last, deliberately: the spreadsheet register style for every list view
// has to win over the per-page table styling it replaces.
import './styles/ledger-grid.css'
// Beautified dialogs + confirmations (rounded edges, dividers, soft shadow).
import './styles/modals.css'
import { initTableTools } from './utils/tableTools'
import App from './App.tsx'
import { consumeTenantBootstrap } from './utils/tenantBootstrap'
import { applyStoredBackground } from './config/appearance'
import './styles/appearance.css'

// Cross-host tenant handoff: when the apex login redirects a user to
// their tenant subdomain, it stuffs the auth token into the URL
// fragment (``localStorage`` doesn't cross origins). We must consume
// it BEFORE React mounts so the very first API call already has the
// token in storage. ``replaceState`` strips the fragment so it
// doesn't leak into history. Safe no-op when there's no fragment.
consumeTenantBootstrap()

// The user's own background colour, before the first paint so there is no flash of the default.
applyStoredBackground()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

// Sort / filter / totals on every list view. Attaches to tables already
// on the page, so no page component needs to know about it.
initTableTools()
