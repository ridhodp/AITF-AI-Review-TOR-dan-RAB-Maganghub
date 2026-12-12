import { QueryClient } from '@tanstack/react-query'
import { useAuth } from './hooks/useAuth'

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
})

// Data satu pengguna tidak boleh terlihat pengguna berikutnya di tab yang sama,
// dan query yang masih menggantung dari sesi lama tidak boleh dipakai ulang.
useAuth.subscribe((state, previous) => {
  if (previous.user && state.user?.id !== previous.user.id) queryClient.clear()
})
