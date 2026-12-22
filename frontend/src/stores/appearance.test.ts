import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { api } from '../api/client'
import { useAppearance } from './appearance'
import { useAuth } from './auth'
import type { User } from '../types'

vi.mock('../api/client', () => ({ api: vi.fn() }))

function account(id: string): User {
  return { id, username: id, csrf_token: id, appearance: { theme: 'dark', accent: '#0078d4' } }
}

beforeEach(() => {
  vi.resetAllMocks()
  setActivePinia(createPinia())
  vi.stubGlobal('document', { documentElement: { dataset: {}, style: { setProperty: vi.fn() } } })
})
afterEach(() => {
  vi.unstubAllGlobals()
})

it('repaints the page from the restored profile', async () => {
  const appearance = useAppearance()
  vi.mocked(api).mockResolvedValueOnce(account('a'))
  await useAuth().restore()
  expect(document.documentElement.dataset.theme).toBe('dark')
  expect(document.documentElement.style.setProperty).toHaveBeenLastCalledWith(
    '--accent-source',
    '#0078d4',
  )
  expect(appearance.accent).toBe('#0078d4')
})

it('saves the latest choice after a burst of edits', async () => {
  useAuth().user = account('a')
  const appearance = useAppearance()
  const last = { theme: 'light', accent: '#abcdef' }
  vi.mocked(api)
    .mockResolvedValueOnce({ theme: 'light', accent: '#0078d4' })
    .mockResolvedValueOnce(last)
  const write = appearance.setTheme('light')
  appearance.setAccent('#123456')
  appearance.setAccent('#ABCDEF')
  await write
  expect(api).toHaveBeenCalledTimes(2)
  expect(api).toHaveBeenLastCalledWith(
    '/auth/appearance',
    expect.objectContaining({ method: 'PUT', body: JSON.stringify(last) }),
    'a',
  )
  expect(useAuth().user?.appearance).toEqual(last)
})

it('ignores a late save from another session and rolls back failed edits', async () => {
  const auth = useAuth()
  auth.user = account('a')
  const appearance = useAppearance()
  vi.mocked(api)
    .mockResolvedValueOnce({ theme: 'dark', accent: '#abc123' })
    .mockRejectedValueOnce(new Error())
  const write = appearance.setAccent('#abc123')
  auth.user = account('b')
  await write
  expect(auth.user.appearance.accent).toBe('#0078d4')
  await appearance.setAccent('#333333')
  expect(appearance.accent).toBe('#0078d4')
  expect(appearance.saveError).toBeTruthy()
})
