import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // Dev memakai origin yang sama seperti image nginx: /api diteruskan ke backend,
  // jadi CORS dan port dev server (5173, 5174, ...) tidak berpengaruh.
  server: {
    proxy: { '/api': 'http://localhost:8000' },
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: './src/test-setup.ts',
    coverage: { provider: 'v8', reporter: ['text', 'json', 'html'] },
  },
})
