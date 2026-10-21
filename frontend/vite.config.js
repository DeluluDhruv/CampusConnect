import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Vite is the dev server + bundler. The React plugin lets it understand JSX.
// The proxy forwards /api/... requests to the FastAPI backend, so the browser sees ONE address
// (http://localhost:5173). That keeps the login cookie first-party and avoids cross-origin trouble.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
