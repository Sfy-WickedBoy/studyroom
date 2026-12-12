import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
    port: 5173,
    fs: {
      deny: [
        '.env',
        '.env.*',
        '*.{crt,pem,key}',
        '**/.git/**',
        '**/.data/**',
        '**/tmp/**',
        '**/*.sqlite*',
        '**/*.db*',
        '**/.venv/**',
      ],
    },
  },
  build: { target: 'es2022' },
})
