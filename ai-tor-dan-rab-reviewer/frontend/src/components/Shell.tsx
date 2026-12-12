import { useState } from 'react'
import { NavLink, Outlet, useNavigation } from 'react-router-dom'
import logo from '../assets/komdigi-logo-putih.png'
import Icon, { type IconName } from './Icon'
import YearSelect from './YearSelect'
import { MOCK_ACTIVE } from '../api/mockFlag'
import { ROLE_LABEL, useAuth, type UserRole } from '../hooks/useAuth'
import { useTopBarOffset } from '../hooks/useTopBarOffset'

const MENU: Record<UserRole, { to: string; label: string; icon: IconName }[]> = {
  satker: [
    { to: '/dashboard', label: 'Dashboard', icon: 'dasbor' },
    { to: '/pengajuan', label: 'Pengajuan', icon: 'pengajuan' },
    // Checklist, kategori, dan dokumen acuan hanya dibaca oleh Satker; mengubahnya khusus ROCAN.
    { to: '/checklist', label: 'Checklist', icon: 'checklist' },
    { to: '/kategori', label: 'Kategori', icon: 'kategori' },
    { to: '/dokumen-acuan', label: 'Dokumen acuan', icon: 'dokumen' },
  ],
  rocan: [
    { to: '/dashboard', label: 'Dashboard', icon: 'dasbor' },
    { to: '/pengajuan', label: 'Pengajuan', icon: 'pengajuan' },
    { to: '/checklist', label: 'Checklist', icon: 'checklist' },
    { to: '/kategori', label: 'Kategori', icon: 'kategori' },
    { to: '/dokumen-acuan', label: 'Dokumen acuan', icon: 'dokumen' },
    { to: '/satuan-kerja', label: 'Satuan kerja', icon: 'satker' },
    { to: '/master-ro', label: 'Master RO', icon: 'masterRo' },
  ],
  super_admin: [{ to: '/akun', label: 'Akun', icon: 'akun' }],
}

const COLLAPSED_KEY = 'menu-ringkas'

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === '1'
  } catch {
    return false
  }
}

export default function Shell() {
  const user = useAuth((state) => state.user)
  const logout = useAuth((state) => state.logout)
  // Halaman dimuat terpisah (lazy); beri tanda selama berkasnya diunduh.
  const loading = useNavigation().state === 'loading'
  // Layar sempit: menu dilipat di balik tombol; tertutup lagi setelah tautan dipilih.
  const [menuOpen, setMenuOpen] = useState(false)
  // Layar lebar: menu bisa diringkas jadi ikon saja (seperti AIREN); diingat di browser ini.
  const [collapsed, setCollapsed] = useState(readCollapsed)
  // Judul kolom tabel menempel tepat di bawah bilah atas saat halaman digulir (TableScroll).
  useTopBarOffset()
  if (!user) return null

  function toggleCollapsed() {
    const next = !collapsed
    setCollapsed(next)
    try {
      localStorage.setItem(COLLAPSED_KEY, next ? '1' : '0')
    } catch {
      // Penyimpanan tidak tersedia: pilihan berlaku sampai halaman dimuat ulang.
    }
  }

  const unit = user.unit_eselon2_name ?? user.unit_eselon1_name
  return (
    <div className={collapsed ? 'shell shell-ringkas' : 'shell'}>
      <a className="lewati" href="#konten">Lewati ke konten</a>
      {loading && <div className="memuat-rute" role="progressbar" aria-label="Memuat halaman" />}
      <header className="rel">
        <div className="rel-nama">
          <img src={logo} alt="Komdigi" width={73} height={52} />
          <span className="rel-label">Reviu TOR dan RAB</span>
        </div>
        <button
          type="button" className="button rel-tombol-menu" aria-expanded={menuOpen} aria-controls="menu-utama"
          onClick={() => setMenuOpen(!menuOpen)}
        >
          <Icon name={menuOpen ? 'tutup' : 'menu'} size={18} />Menu
        </button>
        <div
          id="menu-utama" className={menuOpen ? 'rel-menu rel-menu-terbuka' : 'rel-menu'}
          onClick={(event) => { if ((event.target as Element).closest('a')) setMenuOpen(false) }}
        >
          <nav aria-label="Menu utama">
            {MENU[user.role].map((item) => (
              // Saat diringkas teksnya tersembunyi secara visual saja, jadi nama tautan tetap terbaca.
              <NavLink key={item.to} to={item.to} title={collapsed ? item.label : undefined}>
                <Icon name={item.icon} /><span className="rel-label">{item.label}</span>
              </NavLink>
            ))}
          </nav>
          <div className="rel-akun">
            <NavLink to="/kata-sandi" className="rel-sandi" title={collapsed ? 'Ubah kata sandi' : undefined}>
              <Icon name="kunci" size={18} /><span className="rel-label">Ubah kata sandi</span>
            </NavLink>
            <button type="button" className="rel-keluar" onClick={logout} title={collapsed ? 'Keluar' : undefined}>
              <Icon name="keluar" size={18} /><span className="rel-label">Keluar</span>
            </button>
          </div>
        </div>
      </header>
      <div className="kanan">
        <div className="bilah-atas">
          <button
            type="button" className="bilah-lipat" aria-pressed={collapsed} onClick={toggleCollapsed}
            title={collapsed ? 'Tampilkan nama menu' : 'Ringkas menu'}
          >
            <Icon name="lipat" size={18} /><span className="sr-only">Ringkas menu</span>
          </button>
          {user.role !== 'super_admin' && <YearSelect />}
          <div className="bilah-pengguna">
            <strong>{user.username}</strong>
            <span>{ROLE_LABEL[user.role]}{unit ? ` · ${unit}` : ''}</span>
          </div>
        </div>
        <main className="lembar" id="konten" tabIndex={-1}>
          {MOCK_ACTIVE && (
            <p className="banner-contoh" role="note">
              Mode data contoh: fitur yang belum ada di backend memakai data lokal di browser ini.
            </p>
          )}
          <Outlet />
        </main>
      </div>
    </div>
  )
}
