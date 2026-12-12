import { defineConfig } from 'vite'

// Landing dilayani Nginx di "/", tetapi semua asetnya diberi awalan /jeli/ supaya tidak bentrok dengan SPA aplikasi
// (yang memakai /assets/ dan menjawab semua rute lain dengan index.html).
export default defineConfig({
  base: '/jeli/',
  build: {
    outDir: 'dist',
    target: 'es2020',
    sourcemap: false,
    assetsInlineLimit: 0, // tanpa data: URI, supaya CSP img-src/font-src tetap ketat
    chunkSizeWarningLimit: 700,
  },
  server: { port: 5180 },
})
