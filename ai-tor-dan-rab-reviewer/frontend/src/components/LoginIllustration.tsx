/**
 * Ilustrasi halaman masuk: meja reviu dengan TOR, RAB, kaca pembesar, checklist, dan cap.
 * Hiasan saja (aria-hidden). Kotak-kotak kecil memakai warna logo Komdigi.
 */
export default function LoginIllustration() {
  return (
    <svg aria-hidden="true" viewBox="0 0 440 340" className="ilustrasi" focusable="false">
      <circle cx="232" cy="178" r="146" className="il-latar" />

      {/* Kotak motif logo */}
      <rect x="34" y="58" width="18" height="18" rx="4" className="il-merah" />
      <rect x="388" y="36" width="26" height="26" rx="6" className="il-cyan" />
      <rect x="404" y="252" width="16" height="16" rx="4" className="il-kuning" />
      <rect x="22" y="292" width="22" height="22" rx="5" className="il-biru" />
      <rect x="356" y="88" width="12" height="12" rx="3" className="il-kuning" />

      {/* TOR */}
      <g transform="rotate(-7 170 180)">
        <rect x="92" y="62" width="156" height="206" rx="14" className="il-kertas" />
        <path d="M216 62h18a14 14 0 0 1 14 14v18z" className="il-lipatan" />
        <circle cx="132" cy="96" r="4.5" className="il-mata" />
        <circle cx="152" cy="96" r="4.5" className="il-mata" />
        <path d="M134 108q8 7 16 0" className="il-senyum" />
        <rect x="112" y="128" width="78" height="9" rx="4.5" className="il-judul" />
        <rect x="112" y="148" width="116" height="7" rx="3.5" className="il-baris" />
        <rect x="112" y="163" width="104" height="7" rx="3.5" className="il-baris" />
        <rect x="112" y="178" width="112" height="7" rx="3.5" className="il-baris" />
        <rect x="112" y="193" width="70" height="7" rx="3.5" className="il-baris" />
        <text x="190" y="102" className="il-label">TOR</text>
      </g>

      {/* RAB dengan tabel anggaran */}
      <g transform="rotate(5 292 196)">
        <rect x="214" y="96" width="164" height="196" rx="14" className="il-kertas" />
        <circle cx="252" cy="126" r="4.5" className="il-mata" />
        <circle cx="272" cy="126" r="4.5" className="il-mata" />
        <rect x="232" y="146" width="128" height="18" rx="4" className="il-kepala-tabel" />
        {[172, 194, 216, 238].map((y) => (
          <g key={y}>
            <rect x="232" y={y} width="62" height="14" rx="3" className="il-sel" />
            <rect x="300" y={y} width="60" height="14" rx="3" className={y === 216 ? 'il-sel-sorot' : 'il-sel'} />
          </g>
        ))}
        <text x="232" y="276" className="il-label">RAB</text>
      </g>

      {/* Cap keputusan */}
      <g transform="rotate(-12 178 236)">
        <rect x="128" y="218" width="104" height="36" rx="7" className="il-cap" />
        <rect x="133" y="223" width="94" height="26" rx="5" className="il-cap" />
        <text x="180" y="241" textAnchor="middle" className="il-cap-teks">Disetujui</text>
      </g>

      {/* Kartu checklist */}
      <g>
        <rect x="30" y="170" width="112" height="98" rx="12" className="il-kertas il-bayang" />
        {[0, 1, 2].map((row) => (
          <g key={row} transform={`translate(44 ${186 + row * 26})`}>
            <rect width="16" height="16" rx="4" className={row === 2 ? 'il-kotak-salah' : 'il-kotak-benar'} />
            <path d={row === 2 ? 'M5 5l6 6M11 5l-6 6' : 'M4 8.5l3 3 5-6'} className="il-tanda" />
            <rect x="24" y="5" width={row === 1 ? 46 : 62} height="6" rx="3" className="il-baris" />
          </g>
        ))}
      </g>

      {/* Kaca pembesar di atas sel yang sedang diperiksa */}
      <g className="il-lup">
        <line x1="352" y1="254" x2="392" y2="294" className="il-gagang" />
        <circle cx="330" cy="230" r="32" className="il-lensa" />
      </g>
    </svg>
  )
}
