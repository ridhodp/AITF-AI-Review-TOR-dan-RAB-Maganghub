import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import apiClient from './api/client'
import SelectEnhancer from './components/SelectEnhancer'
import './index.css'
import { queryClient } from './queryClient'
import { routes } from './routes'

async function start() {
  // Data contoh hanya di `npm run dev`. Kondisinya ditulis langsung (bukan MOCK_ACTIVE dari modul lain)
  // supaya bundler melihat konstanta dan membuang import() beserta chunk-nya; check-no-mock memastikannya.
  if (import.meta.env.MODE === 'development' && import.meta.env.VITE_MOCK_API !== 'false') {
    const { installMock } = await import('./api/mock')
    installMock(apiClient)
  }
  // Mode demo portofolio (`vite build --mode demo`): jawaban API rekaman, tanpa backend.
  if (import.meta.env.MODE === 'demo') {
    const { installDemo } = await import('./demo/adapter')
    await import('./demo/demo.css')
    await installDemo(apiClient)
  }
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={createBrowserRouter(routes)} />
      </QueryClientProvider>
      <SelectEnhancer />
    </StrictMode>,
  )
}

void start()
