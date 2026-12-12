import { Navigate } from 'react-router-dom'
import { homeFor, useAuth } from '../hooks/useAuth'

export default function Home() {
  const user = useAuth((state) => state.user)
  return <Navigate to={user ? homeFor(user.role) : '/masuk'} replace />
}
