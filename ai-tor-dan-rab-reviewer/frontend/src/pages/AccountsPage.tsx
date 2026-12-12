import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useForm, useWatch } from 'react-hook-form'
import { errorMessage } from '../api/errors'
import { createUser, deactivateUser, deleteUser, listUsers, updateUser, type User, type UserPatch } from '../api/users'
import DataTable from '../components/DataTable'
import FilterPanel from '../components/FilterPanel'
import { useFilterDraft } from '../hooks/useFilterDraft'
import IconButton from '../components/IconButton'
import Pagination from '../components/Pagination'
import Panel from '../components/Panel'
import StatusMark from '../components/StatusMark'
import Switch from '../components/Switch'
import UnitSelect from '../components/UnitSelect'
import { ROLE_LABEL, useAuth, type UserRole } from '../hooks/useAuth'
import { useConfirm } from '../hooks/useConfirm'
import { usePageSize } from '../hooks/usePageSize'
import { usePageTitle } from '../hooks/usePageTitle'

const ROLES = Object.keys(ROLE_LABEL) as UserRole[]

type FormValues = { username: string; password: string; role: UserRole; unit_eselon1_code: string; unit_eselon2_code: string }

// Nama unit diisi backend dari daftar satuan kerja; frontend cukup mengirim kodenya.
const NO_UNITS = { unit_eselon1_code: null, unit_eselon1_name: null, unit_eselon2_code: null, unit_eselon2_name: null }

function AccountForm({ account, onClose }: { account: User | null; onClose: () => void }) {
  const queryClient = useQueryClient()
  const { register, handleSubmit, control, formState, setValue } = useForm<FormValues>({
    defaultValues: {
      username: account?.username ?? '',
      password: '',
      role: account?.role ?? 'satker',
      unit_eselon1_code: account?.unit_eselon1_code ?? '',
      unit_eselon2_code: account?.unit_eselon2_code ?? '',
    },
  })
  const { dirtyFields, isSubmitting } = formState
  const [role, eselon1, eselon2] = useWatch({ control, name: ['role', 'unit_eselon1_code', 'unit_eselon2_code'] })
  const isSatker = role === 'satker'

  function chooseUnit(code1: string, code2: string) {
    setValue('unit_eselon1_code', code1, { shouldDirty: true })
    setValue('unit_eselon2_code', code2, { shouldDirty: true })
  }

  const save = useMutation({
    mutationFn: (values: FormValues) => {
      const units = isSatker ? { ...NO_UNITS, unit_eselon1_code: values.unit_eselon1_code, unit_eselon2_code: values.unit_eselon2_code } : NO_UNITS
      if (!account) return createUser({ username: values.username.trim(), password: values.password, role: values.role, ...units })
      // Hanya field yang berubah: backend salah menafsirkan null pada field wajib.
      const patch: UserPatch = {}
      if (dirtyFields.username) patch.username = values.username.trim()
      if (values.password) patch.password = values.password
      if (dirtyFields.role) patch.role = values.role
      if (!isSatker) {
        if (account.role === 'satker') Object.assign(patch, NO_UNITS)
      } else if (dirtyFields.role || dirtyFields.unit_eselon1_code || dirtyFields.unit_eselon2_code) {
        Object.assign(patch, units)
      }
      return updateUser(account.id, patch)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['users'] })
      onClose()
    },
  })

  return (
    <Panel title={account ? 'Ubah akun' : 'Tambah akun'} onClose={onClose}>
      <form className="formulir" onSubmit={handleSubmit((values) => save.mutateAsync(values).then(() => {}, () => {}))}>
        <div className="field">
          <label htmlFor="username">Username</label>
          <input
            id="username" className="kode" minLength={3} maxLength={30} pattern="[A-Za-z0-9]+" required
            autoCapitalize="none" spellCheck={false} {...register('username')}
          />
          <small>Huruf dan angka saja, 3–30 karakter. Tidak membedakan huruf besar dan kecil saat masuk.</small>
        </div>
        <div className="field">
          <label htmlFor="password">{account ? 'Kata sandi baru' : 'Kata sandi'}</label>
          <input
            id="password" type="password" autoComplete="new-password" minLength={8} maxLength={128} required={!account}
            {...register('password')}
          />
          <small>{account ? 'Kosongkan bila tidak diganti. Minimal 8 karakter.' : 'Minimal 8 karakter.'}</small>
        </div>
        <div className="field">
          <label htmlFor="role">Peran</label>
          <select id="role" {...register('role')}>
            {ROLES.map((role) => <option key={role} value={role}>{ROLE_LABEL[role]}</option>)}
          </select>
        </div>
        {isSatker && <UnitSelect eselon1={eselon1} eselon2={eselon2} onChange={chooseUnit} />}
        <input type="hidden" {...register('unit_eselon1_code')} />
        <input type="hidden" {...register('unit_eselon2_code')} />
        {save.isError && <p className="pesan-error" role="alert">{errorMessage(save.error)}</p>}
        <div className="aksi">
          <button className="button button-primary" disabled={save.isPending || isSubmitting}>
            {account ? 'Simpan perubahan' : 'Buat akun'}
          </button>
        </div>
      </form>
    </Panel>
  )
}

export default function AccountsPage() {
  usePageTitle('Akun')
  const queryClient = useQueryClient()
  const [role, setRole] = useState<UserRole | ''>('')
  const [offset, setOffset] = useState(0)
  const filter = useFilterDraft({ role })
  const [pageSize, setPageSize] = usePageSize('akun')
  // undefined: panel tertutup; null: akun baru
  const [editing, setEditing] = useState<User | null | undefined>(undefined)
  const [confirmDialog, confirm] = useConfirm()
  const me = useAuth((state) => state.user)

  const users = useQuery({ queryKey: ['users', role, offset, pageSize], queryFn: () => listUsers({ role: role || undefined, limit: pageSize, offset }) })
  const rows = users.data?.rows ?? []
  const setActive = useMutation({
    mutationFn: async (user: User): Promise<void> => {
      if (user.is_active) await deactivateUser(user.id)
      else await updateUser(user.id, { is_active: true })
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['users'] }),
  })

  const remove = useMutation({
    mutationFn: (user: User) => deleteUser(user.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['users'] }),
  })

  async function confirmDelete(user: User) {
    if (await confirm({
      title: 'Hapus akun?',
      message: <p><strong>{user.username}</strong> dihapus permanen dan tidak bisa dikembalikan. Akun yang sudah punya pengajuan tidak bisa dihapus; nonaktifkan saja.</p>,
      confirmLabel: 'Hapus', danger: true,
    })) remove.mutate(user)
  }

  async function toggle(user: User) {
    if (user.is_active && !(await confirm({
      title: 'Nonaktifkan akun?',
      message: <p><strong>{user.username}</strong> tidak bisa masuk sampai akunnya diaktifkan lagi. Sesi aktifnya dicabut.</p>,
      confirmLabel: 'Nonaktifkan', danger: true,
    }))) return
    setActive.mutate(user)
  }

  return (
    <>
      <div className="kepala">
        <div>
          <h1>Akun</h1>
          <p>Akun Satuan Kerja, ROCAN, dan Super Admin yang dapat masuk ke sistem.</p>
        </div>
        <button type="button" className="button button-primary" onClick={() => setEditing(null)}>Tambah akun</button>
      </div>

      <FilterPanel
        title="akun" active={!!role} changed={filter.changed}
        onApply={() => { setRole(filter.draft.role); setOffset(0) }}
        onClear={() => { setRole(''); filter.reset({ role: '' }); setOffset(0) }}
      >
        <div className="field">
          <label htmlFor="saring-peran">Saring peran</label>
          <select id="saring-peran" value={filter.draft.role} onChange={(event) => filter.set({ role: event.target.value as UserRole | '' })}>
            <option value="">Semua peran</option>
            {ROLES.map((item) => <option key={item} value={item}>{ROLE_LABEL[item]}</option>)}
          </select>
        </div>
      </FilterPanel>

      {users.isError && <p className="pesan-error" role="alert">{errorMessage(users.error)}</p>}
      {setActive.isError && <p className="pesan-error" role="alert">{errorMessage(setActive.error)}</p>}
      {remove.isError && <p className="pesan-error" role="alert">{errorMessage(remove.error)}</p>}
      {users.isPending && <p className="redup">Memuat akun…</p>}
      {users.isSuccess && !rows.length && <p className="kosong">Belum ada akun dengan peran ini. Pilih “Tambah akun” untuk membuatnya.</p>}

      {!!rows.length && (
        <DataTable
          numbered offset={offset} rows={rows} rowKey={(user) => user.id}
          rowClassName={(user) => (editing?.id === user.id ? 'dipilih' : undefined)}
          columns={[
            { id: 'username', header: 'Username', sortValue: (user) => user.username, cell: (user) => <span className="kode">{user.username}</span> },
            { id: 'peran', header: 'Peran', sortValue: (user) => ROLE_LABEL[user.role], cell: (user) => ROLE_LABEL[user.role] },
            {
              id: 'unit', header: 'Satuan kerja', sortValue: (user) => user.unit_eselon2_name,
              cell: (user) => <>{user.unit_eselon2_name ?? <span className="redup">–</span>}{user.unit_eselon1_name && <small>{user.unit_eselon1_name}</small>}</>,
            },
            {
              id: 'status', header: 'Status', sortValue: (user) => (user.is_active ? 0 : 1),
              cell: (user) => <StatusMark tone={user.is_active ? 'ok' : 'idle'} label={user.is_active ? 'Aktif' : 'Nonaktif'} />,
            },
            {
              id: 'aksi', header: 'Tindakan',
              cell: (user) => (
                <div className="aksi aksi-ikon">
                  <Switch checked={user.is_active} label={`Aktif: ${user.username}`} disabled={setActive.isPending} onChange={() => toggle(user)} />
                  <IconButton icon="ubah" label="Ubah" onClick={() => setEditing(user)} />
                  <IconButton
                    icon="hapus" label="Hapus" danger disabled={remove.isPending || user.id === me?.id}
                    title={user.id === me?.id ? 'Akun sendiri tidak bisa dihapus' : undefined} onClick={() => confirmDelete(user)}
                  />
                </div>
              ),
            },
          ]}
        />
      )}
      <Pagination
        offset={offset} shown={rows.length} total={users.data?.total ?? null} pageSize={pageSize} onChange={setOffset}
        onPageSize={(size) => { setPageSize(size); setOffset(0) }}
      />

      {editing !== undefined && (
        <AccountForm key={editing?.id ?? 'baru'} account={editing} onClose={() => setEditing(undefined)} />
      )}
      {confirmDialog}
    </>
  )
}
