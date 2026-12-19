import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { cpSync } from 'node:fs'
import { join } from 'node:path'

export default defineConfig({
  plugins: [
    react(),
    {
      name: 'local-pdf-resources',
      apply: 'build',
      writeBundle({ dir }) {
        if (!dir) return
        // PDF.js requests CMaps and fallback fonts by their original file names.
        for (const entry of ['cmaps', 'standard_fonts', 'iccs', 'wasm', 'LICENSE']) {
          cpSync(join('node_modules/pdfjs-dist', entry), join(dir, 'pdfjs', entry), { recursive: true })
        }
      },
    },
  ],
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
