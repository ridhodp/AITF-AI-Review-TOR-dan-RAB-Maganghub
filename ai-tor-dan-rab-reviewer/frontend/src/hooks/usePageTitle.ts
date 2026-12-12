import { useEffect } from 'react'

export const APP_TITLE = 'Reviu TOR dan RAB'

/** Judul tab browser: "<halaman> · Reviu TOR dan RAB". Tanpa judul (data belum dimuat) memakai nama aplikasi saja. */
export function usePageTitle(title?: string | null): void {
  useEffect(() => {
    document.title = title ? `${title} · ${APP_TITLE}` : APP_TITLE
  }, [title])
}
