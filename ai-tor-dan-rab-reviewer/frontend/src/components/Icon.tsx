// Ikon garis 24x24 buatan sendiri, untuk menu dan tombol aksi tabel; selalu hiasan (aria-hidden).
const PATHS = {
  dasbor: 'M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z',
  pengajuan: 'M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6',
  checklist: 'M4 6l2 2 3-3M4 12l2 2 3-3M4 18l2 2 3-3M12 7h8M12 13h8M12 19h8',
  kategori: 'M3 12V4h8l10 10-8 8zM7.5 8a.5.5 0 1 0 1 0 .5.5 0 0 0-1 0',
  dokumen: 'M5 4h9a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h9M9 8h5',
  masterRo: 'M12 4c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 7v10c0 1.7 3.6 3 8 3s8-1.3 8-3V7M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
  satker: 'M4 21V6l8-3 8 3v15M2 21h20M9 21v-4h6v4M8 8h2M14 8h2M8 12h2M14 12h2',
  akun: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21a7 7 0 0 1 14 0M17 11a3 3 0 1 0 0-6M22 21a6 6 0 0 0-4-5.6',
  keluar: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10',
  mata: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  menu: 'M4 7h16M4 12h16M4 17h16',
  kunci: 'M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4M12 15v2',
  lipat: 'M4 4h16v16H4zM9 4v16M15 10l-2 2 2 2',
  tutup: 'M6 6l12 12M18 6L6 18',
  ubah: 'M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4',
  tambah: 'M12 5v14M5 12h14',
  salin: 'M9 9h11v11H9zM5 15V4h11',
  ulang: 'M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5',
  hapus: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  mataTutup: 'M3 3l18 18M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4M6.6 6.6C3.9 8.4 2 12 2 12s3.6 7 10 7a9.6 9.6 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2',
} as const

export type IconName = keyof typeof PATHS

export default function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" className="ikon"
    >
      <path d={PATHS[name]} />
    </svg>
  )
}
