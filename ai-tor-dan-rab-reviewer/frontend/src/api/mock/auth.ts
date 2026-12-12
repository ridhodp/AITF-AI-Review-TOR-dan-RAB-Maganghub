import { useAuth, type AuthUser, type UserRole } from '../../hooks/useAuth'
import { fail, type MockReply } from './router'

export function currentUser(): AuthUser | null {
  return useAuth.getState().user
}

/** Peran tidak diizinkan → 403, seperti `require_role` di backend. */
export function forbidUnless(...roles: UserRole[]): MockReply | null {
  const user = currentUser()
  if (!user) return fail(401, 'Token tidak valid')
  return roles.includes(user.role) ? null : fail(403, 'Akses ditolak')
}
