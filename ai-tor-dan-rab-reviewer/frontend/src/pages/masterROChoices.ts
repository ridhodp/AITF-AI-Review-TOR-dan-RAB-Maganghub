import type { CodeLabel, HierarchyLevel } from '../api/masterData'

/** Pilihan Program → Kegiatan → KRO → RO di form Master RO (lihat MasterROHierarchy). */
export const LEVELS: readonly (readonly [HierarchyLevel, string])[] = [
  ['program', 'Program'], ['activity', 'Kegiatan'], ['kro', 'KRO'], ['ro', 'RO'],
]
export const NEW = '__baru__'

/** Pilihan satu tingkat: kode yang sudah ada (nama terkunci), atau baru (kode dan nama diisi). */
export type Choice = CodeLabel & { isNew: boolean }
export type Choices = Record<HierarchyLevel, Choice>

export const emptyChoice: Choice = { code: '', name: '', isNew: false }
export const emptyChoices: Choices = { program: emptyChoice, activity: emptyChoice, kro: emptyChoice, ro: emptyChoice }
export const fromRow = (row: Record<HierarchyLevel, CodeLabel>): Choices =>
  Object.fromEntries(LEVELS.map(([level]) => [level, { ...row[level], isNew: false }])) as Choices
export const choicesReady = (choices: Choices) => LEVELS.every(([level]) => choices[level].code.trim() && choices[level].name.trim())

export const STRUCTURE_KEY = ['master-data', 'structure']
