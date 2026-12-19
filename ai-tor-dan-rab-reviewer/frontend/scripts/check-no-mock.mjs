// Gagalkan build bila kode lapisan data contoh ikut masuk ke dist/ (termasuk image Docker).
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const MARKERS = ['__MOCK_LAYER__', '__DEMO_MODE__']
const root = fileURLToPath(new URL('../dist/', import.meta.url))

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? files(path) : [path]
  })
}

const leaked = files(root).filter((path) => /\.(js|html)$/.test(path) && MARKERS.some((marker) => readFileSync(path, 'utf8').includes(marker)))

if (leaked.length) {
  console.error(`Kode data contoh atau mode demo ikut ter-build (${MARKERS.join(', ')}) di:\n${leaked.join('\n')}`)
  process.exit(1)
}
console.log('check-no-mock: build produksi bersih dari data contoh.')
