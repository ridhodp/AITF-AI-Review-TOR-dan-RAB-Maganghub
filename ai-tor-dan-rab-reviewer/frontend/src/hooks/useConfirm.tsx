import { useCallback, useState, type ReactNode } from 'react'
import ConfirmDialog, { type ConfirmOptions } from '../components/ConfirmDialog'

type Request = ConfirmOptions & { resolve: (ok: boolean) => void }

/**
 * Konfirmasi bergaya aplikasi, pengganti `window.confirm` yang tampilannya tidak bisa diatur.
 *
 *   const [confirmDialog, confirm] = useConfirm()
 *   if (!(await confirm({ title, message, confirmLabel: 'Hapus', danger: true }))) return
 *   ...
 *   return <>{confirmDialog} ...</>
 */
export function useConfirm(): [ReactNode, (options: ConfirmOptions) => Promise<boolean>] {
  const [request, setRequest] = useState<Request | null>(null)
  const confirm = useCallback(
    (options: ConfirmOptions) => new Promise<boolean>((resolve) => setRequest({ ...options, resolve })),
    [],
  )
  const answer = (ok: boolean) => {
    request?.resolve(ok)
    setRequest(null)
  }
  return [request && <ConfirmDialog key={request.title} {...request} onAnswer={answer} />, confirm]
}

