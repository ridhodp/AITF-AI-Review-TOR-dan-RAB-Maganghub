// Gagalkan build bila kode lapisan data contoh ikut masuk ke dist/ (termasuk image Docker).
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const MARKER = '__MOCK_LAYER__'
const root = fileURLToPath(new URL('../dist/', import.meta.url))

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? files(path) : [path]
  })
}

const leaked = files(root).filter((path) => /\.(js|html)$/.test(path) && readFileSync(path, 'utf8').includes(MARKER))

if (leaked.length) {
  console.error(`Kode data contoh ikut ter-build (${MARKER}) di:\n${leaked.join('\n')}`)
  process.exit(1)
}
console.log('check-no-mock: build produksi bersih dari data contoh.')
