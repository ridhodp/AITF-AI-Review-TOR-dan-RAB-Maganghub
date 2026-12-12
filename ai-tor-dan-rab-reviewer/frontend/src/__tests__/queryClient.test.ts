import { beforeEach, describe, expect, it, vi } from 'vitest'
import { queryClient } from '../queryClient'
import { signIn, testUser } from '../test-utils'

vi.mock('../api/client')

describe('queryClient', () => {
  beforeEach(() => {
    signIn(testUser('rocan'))
    queryClient.setQueryData(['requests', ''], [{ id: 'r1' }])
  })

  it('drops cached data when the user signs out', () => {
    signIn(null)
    expect(queryClient.getQueryData(['requests', ''])).toBeUndefined()
  })

  it('drops cached data when another user signs in on the same tab', () => {
    signIn(testUser('satker'))
    expect(queryClient.getQueryData(['requests', ''])).toBeUndefined()
  })

  it('keeps cached data while the same user stays signed in', () => {
    signIn(testUser('rocan'))
    expect(queryClient.getQueryData(['requests', ''])).toEqual([{ id: 'r1' }])
  })
})
