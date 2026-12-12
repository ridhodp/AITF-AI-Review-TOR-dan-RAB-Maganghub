import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { signIn, testUser } from '../../test-utils'
import RouteError from '../RouteError'

vi.mock('../../api/client')

function Boom({ error }: { error: Error }): never {
  throw error
}

function renderFailing(error: Error, standalone = false) {
  const router = createMemoryRouter([{ path: '/', element: <Boom error={error} />, errorElement: <RouteError standalone={standalone} /> }])
  return render(<RouterProvider router={router} />)
}

describe('RouteError', () => {
  afterEach(() => vi.restoreAllMocks())

  it('replaces a crashed page with a way out in Indonesian', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    signIn(testUser('rocan'))
    renderFailing(new Error('x is undefined'))

    expect(screen.getByRole('alert')).toHaveTextContent('Halaman tidak dapat ditampilkan')
    expect(screen.getByRole('button', { name: 'Muat ulang' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ke beranda' })).toHaveAttribute('href', '/dashboard')
    expect(document.title).toBe('Terjadi kesalahan · Reviu TOR dan RAB')
  })

  it('asks for a reload when a page file from an older deploy is gone', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    signIn(null)
    renderFailing(new TypeError('Failed to fetch dynamically imported module: /assets/VerificationPage-abc.js'), true)

    expect(screen.getByRole('alert')).toHaveTextContent('Versi aplikasi telah diperbarui')
    expect(screen.getByRole('link', { name: 'Ke beranda' })).toHaveAttribute('href', '/masuk')
    expect(screen.getByRole('main')).toBeInTheDocument()
  })
})
