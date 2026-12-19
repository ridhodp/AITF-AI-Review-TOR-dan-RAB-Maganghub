// Akun mode demo (tanpa backend). Hanya dipakai bila build dibuat dengan `--mode demo`.
export type DemoRole = 'satker' | 'rocan' | 'super_admin'

export const DEMO_ACCOUNTS: { role: DemoRole; username: string; password: string; label: string; desc: string }[] = [
  { role: 'satker', username: 'satker.demo', password: 'demo123', label: 'Satuan Kerja', desc: 'Mengajukan TOR & RAB dan membaca hasil reviu' },
  { role: 'rocan', username: 'rocan.demo', password: 'demo123', label: 'ROCAN', desc: 'Memverifikasi hasil reviu AI dan mengelola acuan' },
  { role: 'super_admin', username: 'admin.demo', password: 'demo123', label: 'Super Admin', desc: 'Mengelola akun pengguna' },
]
