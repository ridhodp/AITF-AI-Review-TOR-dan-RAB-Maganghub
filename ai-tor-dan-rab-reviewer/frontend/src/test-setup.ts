import '@testing-library/jest-dom'
import { afterEach } from 'vitest'

// jsdom belum menjalankan dialog modal; cukup tiru keadaan terbuka/tertutup dan event close.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function () {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
}

// Pilihan yang diingat di localStorage (mis. baris per halaman) tidak boleh terbawa ke tes berikutnya.
afterEach(() => {
  localStorage.clear()
  sessionStorage.clear()
})
