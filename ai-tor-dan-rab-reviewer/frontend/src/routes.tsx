import type { ComponentType } from 'react'
import type { RouteObject } from 'react-router-dom'
import Home from './components/Home'
import RequireRole from './components/RequireRole'
import RouteError from './components/RouteError'
import Shell from './components/Shell'
import LoginPage from './pages/LoginPage'
import NotFoundPage from './pages/NotFoundPage'

/** Halaman dimuat saat pertama dibuka: Satker tidak mengunduh halaman khusus ROCAN, dan sebaliknya. */
const page = (load: () => Promise<{ default: ComponentType }>) => async () => ({ Component: (await load()).default })

export const routes: RouteObject[] = [
  { path: '/masuk', element: <LoginPage />, errorElement: <RouteError standalone /> },
  {
    element: <RequireRole roles={['satker', 'rocan', 'super_admin']} />,
    errorElement: <RouteError standalone />,
    children: [
      { path: '/', element: <Home /> },
      {
        element: <Shell />,
        children: [
          {
            // Galat halaman tampil di dalam Shell, jadi menu tetap bisa dipakai.
            errorElement: <RouteError />,
            children: [
              { path: '/kata-sandi', lazy: page(() => import('./pages/ChangePasswordPage')) },
              {
                element: <RequireRole roles={['super_admin']} />,
                children: [{ path: '/akun', lazy: page(() => import('./pages/AccountsPage')) }],
              },
              {
                element: <RequireRole roles={['satker', 'rocan']} />,
                children: [
                  { path: '/dashboard', lazy: page(() => import('./pages/DashboardPage')) },
                  // Satker melihat daftar kategori tanpa bisa mengubahnya.
                  { path: '/kategori', lazy: page(() => import('./pages/CategoriesPage')) },
                  { path: '/pengajuan', lazy: page(() => import('./pages/RequestListPage')) },
                  { path: '/pengajuan/:id', lazy: page(() => import('./pages/RequestDetailPage')) },
                  // Satker membaca checklist dan dokumen acuan; halamannya menyembunyikan semua tindakan ubah.
                  { path: '/checklist', lazy: page(() => import('./pages/ChecklistPage')) },
                  { path: '/dokumen-acuan', lazy: page(() => import('./pages/ReferenceDocumentsPage')) },
                  // Isi tabel SBM/BAS; draf hanya untuk ROCAN (server menjawab 404 untuk Satker).
                  { path: '/dokumen-acuan/tabel/:id', lazy: page(() => import('./pages/ReferenceTableDetailPage')) },
                ],
              },
              {
                element: <RequireRole roles={['satker']} />,
                children: [
                  { path: '/pengajuan/baru', lazy: page(() => import('./pages/SubmitRequestPage')) },
                  { path: '/pengajuan/draf/:id', lazy: page(() => import('./pages/SubmitRequestPage')) },
                  { path: '/pengajuan/:id/hasil', lazy: page(() => import('./pages/RequestResultPage')) },
                ],
              },
              {
                element: <RequireRole roles={['rocan']} />,
                children: [
                  { path: '/satuan-kerja', lazy: page(() => import('./pages/UnitsPage')) },
                  { path: '/master-ro', lazy: page(() => import('./pages/MasterROPage')) },
                  { path: '/pengajuan/:id/verifikasi', lazy: page(() => import('./pages/VerificationPage')) },
                ],
              },
              // Tidak mengalihkan ke beranda: beranda yang belum terpasang akan berputar tanpa henti.
              { path: '*', element: <NotFoundPage /> },
            ],
          },
        ],
      },
    ],
  },
]
