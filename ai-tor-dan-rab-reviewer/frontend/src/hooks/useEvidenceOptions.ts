import { useQuery } from '@tanstack/react-query'
import { listReferenceTypes, listTorSections } from '../api/checklistItems'

/** Pilihan bagian TOR dari backend; sinonim judul dikelola di sana. Dipakai formulir Checklist dan Kategori. */
export function useTorSections() {
  return useQuery({ queryKey: ['tor-sections'], queryFn: listTorSections, staleTime: Infinity })
}

/** Jenis dokumen acuan beserta jumlah dokumen aktifnya. Dipakai formulir Checklist dan Kategori. */
export function useReferenceTypes() {
  return useQuery({ queryKey: ['reference-types'], queryFn: listReferenceTypes, staleTime: 30_000 })
}
