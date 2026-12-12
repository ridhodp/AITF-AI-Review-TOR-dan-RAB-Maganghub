import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { errorMessage } from '../api/errors'
import { changeStructure, getStructure, type CodeLabel, type HierarchyLevel, type StructureNode } from '../api/masterData'
import { LEVELS, NEW, STRUCTURE_KEY, emptyChoice, type Choice, type Choices } from './masterROChoices'

/** Simpul untuk setiap tingkat yang sudah dipilih (undefined mulai dari tingkat baru atau yang belum dipilih). */
function chosenNodes(tree: StructureNode[], choices: Choices): (StructureNode | undefined)[] {
  const nodes: (StructureNode | undefined)[] = []
  let siblings: StructureNode[] | undefined = tree
  for (const [level] of LEVELS) {
    const choice = choices[level]
    const node: StructureNode | undefined = choice.isNew ? undefined : siblings?.find((item) => item.code === choice.code)
    nodes.push(node)
    siblings = node?.children
  }
  return nodes
}

/** Kode yang diketik di "+ … baru" ternyata sudah ada: di induk yang sama (bisa dipakai), atau Kegiatan di Program lain. */
type Taken = { node: StructureNode; parent: string | null; sameParent: boolean }

function takenCode(tree: StructureNode[], nodes: (StructureNode | undefined)[], choices: Choices, index: number): Taken | undefined {
  const code = choices[LEVELS[index][0]].code.trim()
  if (!code) return undefined
  if (index === 0) {
    const node = tree.find((item) => item.code === code)
    return node && { node, parent: null, sameParent: true }
  }
  if (index === 1) {
    // Kode Kegiatan unik dalam setahun: bisa saja sudah ada di Program lain.
    for (const program of tree) {
      const node = program.children.find((item) => item.code === code)
      if (node) return { node, parent: program.code, sameParent: !choices.program.isNew && program.code === choices.program.code }
    }
    return undefined
  }
  // KRO dan RO hanya bermakna di dalam induknya; induk baru belum punya anak.
  const node = nodes[index - 1]?.children.find((item) => item.code === code)
  return node && { node, parent: nodes[index - 1]!.code, sameParent: true }
}

/** Ganti kode/nama satu tingkat untuk semua barisnya; tampil di dalam form, bukan dialog bertumpuk. */
function StructureEditor({ year, level, label, path, node, onSaved, onCancel }: {
  year: number; level: HierarchyLevel; label: string; path: string[]; node: StructureNode
  onSaved: (value: CodeLabel) => void; onCancel: () => void
}) {
  const queryClient = useQueryClient()
  const [code, setCode] = useState(node.code)
  const [name, setName] = useState(node.name)
  const save = useMutation({
    mutationFn: () => changeStructure({ fiscal_year: year, level, path, code: code.trim(), name: name.trim() }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['master-data'] })
      await queryClient.invalidateQueries({ queryKey: ['master-ro-rows'] })
      onSaved({ code: code.trim(), name: name.trim() })
    },
  })
  const unchanged = code.trim() === node.code && name.trim() === node.name
  return (
    <div className="ubah-struktur" role="group" aria-label={`Ubah ${label} ${node.code}`}>
      <div className="pasangan-kode">
        <div className="field">
          <label htmlFor={`ubah-${level}-kode`}>Kode {label}</label>
          <input id={`ubah-${level}-kode`} className="kode" maxLength={50} value={code} onChange={(event) => setCode(event.target.value)} />
        </div>
        <div className="field">
          <label htmlFor={`ubah-${level}-nama`}>Nama {label}</label>
          <input id={`ubah-${level}-nama`} maxLength={500} value={name} onChange={(event) => setName(event.target.value)} />
        </div>
      </div>
      <p className="pesan-info">
        Berlaku untuk <strong>{node.row_count} baris</strong> di bawah {label} {node.code} pada tahun {year}, termasuk yang
        sudah dipakai pengajuan (riwayat pengajuan tetap mencatat nama lama). Tahun lain tidak berubah.
      </p>
      {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
      <div className="aksi">
        <button type="button" className="button" onClick={onCancel}>Batal</button>
        <button type="button" className="button button-primary" disabled={save.isPending || unchanged || !code.trim() || !name.trim()}
          onClick={() => save.mutate()}>
          Simpan untuk {node.row_count} baris
        </button>
      </div>
    </div>
  )
}

/**
 * Program → Kegiatan → KRO → RO bertingkat: setiap tingkat hanya menawarkan anak dari pilihan di atasnya, atau "baru".
 * Memilih yang sudah ada memakai namanya (konsisten untuk semua baris); ✎ mengubah satu tingkat untuk semua barisnya.
 */
export default function HierarchyFields({ year, choices, onChange }: { year: number; choices: Choices; onChange: (choices: Choices) => void }) {
  const structure = useQuery({ queryKey: [...STRUCTURE_KEY, year], queryFn: () => getStructure(year) })
  const [editing, setEditing] = useState<HierarchyLevel | null>(null)
  const nodes = chosenNodes(structure.data ?? [], choices)

  function choose(index: number, choice: Choice) {
    const next = { ...choices, [LEVELS[index][0]]: choice }
    // Tingkat di bawahnya bergantung pada pilihan ini: dikosongkan.
    for (const [level] of LEVELS.slice(index + 1)) next[level] = emptyChoice
    setEditing(null)
    onChange(next)
  }

  if (structure.isError) return <p className="pesan-error" role="alert">{errorMessage(structure.error)}</p>
  if (structure.isPending) return <p className="redup">Memuat Program, Kegiatan, KRO, dan RO…</p>

  return (
    <>
      {LEVELS.map(([level, label], index) => {
        const parentLevel = index > 0 ? LEVELS[index - 1][0] : null
        const parentNew = parentLevel !== null && choices[parentLevel].isNew
        const parentChosen = parentLevel === null || !!choices[parentLevel].code || parentNew
        // Induk baru belum punya anak: hanya "+ baru" yang ditawarkan.
        const options = index === 0 ? structure.data : nodes[index - 1]?.children ?? []
        const choice = choices[level]
        const node = nodes[index]
        const path = LEVELS.slice(0, index + 1).map(([part]) => choices[part].code)
        const value = choice.isNew ? NEW : choice.code
        const taken = choice.isNew ? takenCode(structure.data, nodes, choices, index) : undefined
        return (
          <div className="tingkat-hierarki" key={level}>
            <div className="field">
              <label htmlFor={`pilih-${level}`}>{label}</label>
              <select id={`pilih-${level}`} value={value} disabled={!parentChosen}
                onChange={(event) => {
                  const picked = options.find((item) => item.code === event.target.value)
                  choose(index, picked ? { code: picked.code, name: picked.name, isNew: false }
                    : { code: '', name: '', isNew: event.target.value === NEW })
                }}>
                <option value="">{parentChosen ? `Pilih ${label}` : `Pilih ${LEVELS[index - 1][1]} dulu`}</option>
                {options.map((item) => <option key={item.code} value={item.code}>{item.code} — {item.name}</option>)}
                <option value={NEW}>+ {label} baru{parentLevel && choices[parentLevel].code ? ` di ${choices[parentLevel].code}` : ''}</option>
              </select>
            </div>
            {choice.isNew && (
              <div className="pasangan-kode">
                <div className="field">
                  <label htmlFor={`${level}_code`}>Kode {label}</label>
                  <input id={`${level}_code`} className="kode" maxLength={50} required value={choice.code}
                    onChange={(event) => onChange({ ...choices, [level]: { ...choice, code: event.target.value } })} />
                </div>
                <div className="field">
                  <label htmlFor={`${level}_name`}>Nama {label}</label>
                  <input id={`${level}_name`} maxLength={500} required value={choice.name}
                    onChange={(event) => onChange({ ...choices, [level]: { ...choice, name: event.target.value } })} />
                </div>
              </div>
            )}
            {taken && (
              <div className="pesan-error kode-terpakai" role="status">
                {taken.sameParent
                  ? <>
                      {label} {taken.node.code} sudah ada{taken.parent ? ` di ${LEVELS[index - 1][1]} ${taken.parent}` : ''}: {taken.node.name}.{' '}
                      <button type="button" className="button-polos"
                        onClick={() => choose(index, { code: taken.node.code, name: taken.node.name, isNew: false })}>
                        Pakai {label} {taken.node.code} yang sudah ada
                      </button>
                    </>
                  : <>Kegiatan {taken.node.code} sudah terdaftar di Program {taken.parent}. Satu Kegiatan hanya boleh berada di satu Program; pakai kode lain atau pilih Program {taken.parent}.</>}
              </div>
            )}
            {node && editing !== level && (
              <button type="button" className="button-polos" onClick={() => setEditing(level)}>
                ✎ Ubah {label} {node.code} untuk semua baris ({node.row_count} baris di {year})
              </button>
            )}
            {node && editing === level && (
              <StructureEditor
                year={year} level={level} label={label} path={path} node={node} onCancel={() => setEditing(null)}
                onSaved={(saved) => {
                  setEditing(null)
                  onChange({ ...choices, [level]: { ...saved, isNew: false } })
                }}
              />
            )}
          </div>
        )
      })}
    </>
  )
}
