import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { homeFor, useAuth, type UserRole } from '../hooks/useAuth'

/** Penjaga route di sisi tampilan. Kontrol akses sebenarnya tetap di backend. */
export default function RequireRole({ roles }: { roles: UserRole[] }) {
  const user = useAuth((state) => state.user)
  const location = useLocation()
  // Sesudah masuk, pengguna kembali ke alamat yang tadi dibuka (tautan langsung atau sesi yang berakhir).
  if (!user) return <Navigate to="/masuk" replace state={{ from: `${location.pathname}${location.search}` }} />
  if (!roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />
  return <Outlet />
}
