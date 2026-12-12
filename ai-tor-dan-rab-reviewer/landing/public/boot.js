// Berjalan sebelum paint (sinkron, berkas luar agar lolos CSP). Menandai halaman agar CSS tahu JS aktif
// dan agar loader tidak berkedip pada kunjungan ulang dalam sesi yang sama.
(function () {
  var h = document.documentElement
  h.classList.add('js')
  try { if (sessionStorage.getItem('jeli-seen')) h.classList.add('skip-loader') } catch (e) {}
})()
