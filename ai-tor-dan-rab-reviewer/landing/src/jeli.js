// Jeli, maskot berbulu. Semua dibuat dari geometri dasar Three.js; bulu memakai teknik "shell texturing":
// beberapa lapis cangkang tipis di sekeliling bentuk, tiap lapis membuang piksel yang bukan bagian helai bulu.
// Tidak memuat model, tekstur, atau berkas apa pun dari luar.
//
// Kanvas menutupi seluruh layar dan menetap selama halaman digulir. Halaman memberi tahu di mana Jeli berdiri
// lewat setLayout({ x, feet, scale, rotY, shadow, look }) dan apa yang ia lakukan lewat setPose(nama).
import {
  WebGLRenderer, Scene, PerspectiveCamera, Group, Mesh, SphereGeometry, ShaderMaterial, MeshStandardMaterial,
  InstancedBufferGeometry, InstancedBufferAttribute, Vector3, Vector2, CanvasTexture, PlaneGeometry, MeshBasicMaterial,
  HemisphereLight, DirectionalLight, MathUtils, DoubleSide, SRGBColorSpace, TorusGeometry, CylinderGeometry,
  CircleGeometry, TubeGeometry, CatmullRomCurve3,
} from 'three'
import { mergeVertices } from 'three/examples/jsm/utils/BufferGeometryUtils.js'

const hex = (h) => new Vector3(((h >> 16) & 255) / 255, ((h >> 8) & 255) / 255, (h & 255) / 255)

const PALET = {
  biruAkar: hex(0x8fc8e8), biruUjung: hex(0xeaf7fd),
  kuningAkar: hex(0xe8b414), kuningUjung: hex(0xffee7a),
  sorot: hex(0xcdeeff),
}

// Ukuran badan (satuan dunia). Bentuk mengikuti acuan: tinggi, sisi hampir lurus, sudut membulat lebar.
const BODY = { cy: 1.6, sx: 0.93, sy: 1.5, sz: 0.82, n: 2.9, furLen: 0.11 }

// ---------- bahan bulu ----------
const VERT = /* glsl */ `
attribute float aLayer;
uniform float uFurLen;
uniform vec3 uWind;
uniform float uTime;
varying vec3 vBase;
varying float vH;
varying vec3 vN;
varying vec3 vV;
void main() {
  vec3 n = normalize(normal);
  float h = aLayer;
  vec3 p = position + n * h * uFurLen;
  vec4 wp = modelMatrix * vec4(p, 1.0);
  vec3 sway = vec3(sin(uTime * 1.3 + position.y * 3.0), 0.0, cos(uTime * 1.1 + position.x * 3.0)) * 0.006;
  wp.xyz += (uWind + sway + vec3(0.0, -0.03, 0.0)) * h * h;
  vBase = position;
  vH = h;
  vN = normalize(mat3(modelMatrix) * n);
  vV = cameraPosition - wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}
`

const FRAG = /* glsl */ `
precision highp float;
uniform vec3 uRoot;
uniform vec3 uTip;
uniform vec3 uRim;
uniform vec3 uLight;
uniform float uDensity;
uniform float uRadius;
varying vec3 vBase;
varying float vH;
varying vec3 vN;
varying vec3 vV;
float h31(vec3 p) {
  p = fract(p * vec3(0.1031, 0.1030, 0.0973));
  p += dot(p, p.yxz + 33.33);
  return fract((p.x + p.y) * p.z);
}
void main() {
  vec3 q = vBase * uDensity;
  vec3 id = floor(q);
  vec3 f = q - id;
  vec3 c = vec3(h31(id), h31(id + 7.3), h31(id + 19.1)) * 0.6 + 0.2;
  float len = h31(id + 3.7);
  float h = vH;
  if (h > 0.001) {
    float r = uRadius * (1.0 - h * 0.5);
    if (len < h * 0.72 || distance(f, c) > r) discard;
  }
  vec3 N = normalize(vN);
  vec3 V = normalize(vV);
  float ndl = dot(N, normalize(uLight));
  float light = 0.8 + 0.34 * smoothstep(-0.35, 1.0, ndl);
  float ao = mix(0.66, 1.0, pow(h, 0.6));
  vec3 col = mix(uRoot, uTip, pow(h, 0.6)) * (0.93 + 0.14 * h31(id + 11.0));
  float rim = pow(1.0 - max(dot(N, V), 0.0), 2.6) * (0.25 + 0.75 * h);
  col = col * light * ao + uRim * rim * 0.38;
  gl_FragColor = vec4(col, 1.0);
}
`

// Gabungkan titik kembar (jahitan bola) lalu hitung ulang normal supaya cangkang bulu tidak terbelah di jahitan.
function rebuild(geo) {
  geo.deleteAttribute('uv')
  geo.deleteAttribute('normal')
  const g = mergeVertices(geo, 1e-4)
  g.computeVertexNormals()
  return g
}

// Superelipsoid: bola yang "dikotakkan" (n=2 bola, makin besar makin kotak) lalu diskalakan. Dipakai untuk badan.
function superBody({ sx, sy, sz, n }, wideBottom = 0.05) {
  const g = new SphereGeometry(1, 80, 60)
  const pos = g.attributes.position
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i)
    const s = Math.pow(Math.abs(x) ** n + Math.abs(y) ** n + Math.abs(z) ** n, -1 / n)
    const w = 1 + wideBottom * -(y * s)
    pos.setXYZ(i, x * s * sx * w, y * s * sy, z * s * sz * w)
  }
  return rebuild(g)
}

// z permukaan badan pada (x, y), untuk menempelkan mata dan mulut tepat di atas bulu
function surfaceZ(x, y) {
  const xn = Math.min(1, Math.abs(x) / BODY.sx), yn = Math.min(1, Math.abs((y - BODY.cy) / BODY.sy))
  const zn = Math.pow(Math.max(0, 1 - xn ** BODY.n - yn ** BODY.n), 1 / BODY.n)
  return zn * BODY.sz
}

function hornGeometry(rad = 0.26, height = 0.5, bend = 0.08) {
  const g = new SphereGeometry(1, 28, 36)
  const pos = g.attributes.position
  for (let i = 0; i < pos.count; i++) {
    const t = (pos.getY(i) + 1) / 2 // 0 = pangkal, 1 = ujung
    const taper = (1 - t * 0.8) * rad
    pos.setXYZ(i, pos.getX(i) * taper - bend * t * t, t * height, pos.getZ(i) * taper * 0.9)
  }
  return rebuild(g)
}

function limbGeometry(rx, ry, rz) {
  const g = new SphereGeometry(1, 28, 32)
  const pos = g.attributes.position
  for (let i = 0; i < pos.count; i++) {
    const y = pos.getY(i)
    const taper = 1 - 0.22 * Math.max(0, -y)
    pos.setXYZ(i, pos.getX(i) * rx * taper, y * ry, pos.getZ(i) * rz * taper)
  }
  g.translate(0, -ry * 0.88, 0) // poros di bahu
  return rebuild(g)
}

function ellipsoid(rx, ry, rz) {
  const g = new SphereGeometry(1, 24, 20)
  const pos = g.attributes.position
  for (let i = 0; i < pos.count; i++) pos.setXYZ(i, pos.getX(i) * rx, pos.getY(i) * ry, pos.getZ(i) * rz)
  return rebuild(g)
}

function furPart(geo, { len, density, radius, root, tip, layers, shared }) {
  const g = new InstancedBufferGeometry()
  g.index = geo.index
  g.attributes = geo.attributes
  g.instanceCount = layers
  const arr = new Float32Array(layers)
  for (let i = 0; i < layers; i++) arr[i] = i / (layers - 1)
  g.setAttribute('aLayer', new InstancedBufferAttribute(arr, 1))
  const mat = new ShaderMaterial({
    vertexShader: VERT, fragmentShader: FRAG, side: DoubleSide,
    uniforms: {
      uFurLen: { value: len }, uDensity: { value: density }, uRadius: { value: radius },
      uRoot: { value: root }, uTip: { value: tip }, uRim: { value: PALET.sorot },
      uLight: shared.uLight, uWind: shared.uWind, uTime: shared.uTime,
    },
  })
  const mesh = new Mesh(g, mat)
  mesh.frustumCulled = false
  mesh.userData.layers = layers
  return mesh
}

function shadowTexture() {
  const c = document.createElement('canvas')
  c.width = c.height = 128
  const x = c.getContext('2d')
  const gr = x.createRadialGradient(64, 64, 4, 64, 64, 62)
  gr.addColorStop(0, 'rgba(0,28,70,0.5)')
  gr.addColorStop(0.55, 'rgba(0,28,70,0.2)')
  gr.addColorStop(1, 'rgba(0,28,70,0)')
  x.fillStyle = gr
  x.fillRect(0, 0, 128, 128)
  const t = new CanvasTexture(c)
  t.colorSpace = SRGBColorSpace
  return t
}

// Pose: sudut ayun tiap tangan (rad, makin besar makin terangkat ke samping), kaca pembesar, dan tingkat senang
// (joy 0..1: senyum tipis, senyum lebar, lalu mulut terbuka dan mata "^ ^").
const POSES = {
  idle: { armL: 0.12, armR: 0.12, mag: 0, joy: 0.42 },
  inspect: { armL: 2.25, armR: 0.12, mag: 1, joy: 0.55 },
  cheer: { armL: 2.7, armR: 2.7, mag: 0, hops: true, joy: 1 },
}

const FOV = 26
const CAM = { y: 2.0, z: 10.2, lookY: 1.55 }

// ---------- adegan ----------
export function mountJeli(host, { onReady, onFail, still = false } = {}) {
  let renderer
  try {
    renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'default' })
  } catch (e) {
    onFail?.(e)
    return null
  }
  const lowEnd = (navigator.hardwareConcurrency || 4) <= 4 || Math.min(innerWidth, innerHeight) < 600
  const quality = lowEnd ? 0.55 : 1
  renderer.setClearColor(0x000000, 0)
  renderer.domElement.setAttribute('aria-hidden', 'true')
  host.appendChild(renderer.domElement)

  const scene = new Scene()
  const camera = new PerspectiveCamera(FOV, 1, 0.1, 60)
  camera.position.set(0, CAM.y, CAM.z)
  camera.lookAt(0, CAM.lookY, 0)

  const shared = {
    uLight: { value: new Vector3(-0.45, 0.75, 0.55).normalize() },
    uWind: { value: new Vector3() },
    uTime: { value: 0 },
  }
  scene.add(new HemisphereLight(0xffffff, 0x99ccee, 1.0))
  scene.add(new DirectionalLight(0xffffff, 1.4))

  const root = new Group() // titik asal = telapak kaki; dipindah dan diskalakan oleh tata letak halaman
  scene.add(root)
  const jeli = new Group() // seluruh badan: lompat, miring, menoleh
  root.add(jeli)

  const L = (n) => Math.max(8, Math.round(n * quality))
  const parts = []
  const FUR = { density: 52, radius: 0.85 }

  const body = furPart(superBody(BODY), {
    len: BODY.furLen, ...FUR, root: PALET.biruAkar, tip: PALET.biruUjung, layers: L(48), shared,
  })
  body.position.y = BODY.cy
  jeli.add(body); parts.push(body)

  const hornGeo = hornGeometry()
  const horns = [-1, 1].map((s) => {
    const m = furPart(hornGeo, { len: 0.05, density: 62, radius: 0.85, root: PALET.kuningAkar, tip: PALET.kuningUjung, layers: L(22), shared })
    m.position.set(s * 0.6, BODY.cy + BODY.sy - 0.2, 0.02)
    m.rotation.z = -s * 0.36
    m.scale.x = s // cermin: lengkungan menghadap ke dalam di kedua sisi
    jeli.add(m); parts.push(m)
    return m
  })

  const armGeo = limbGeometry(0.2, 0.62, 0.26)
  const arms = [-1, 1].map((s) => {
    const pivot = new Group()
    pivot.position.set(s * 0.99, 1.86, -0.04)
    pivot.userData.side = s
    const m = furPart(armGeo, { len: 0.07, ...FUR, root: PALET.kuningAkar, tip: PALET.kuningUjung, layers: L(26), shared })
    pivot.add(m)
    pivot.rotation.z = s * 0.12
    jeli.add(pivot); parts.push(m)
    return pivot
  })

  const footGeo = ellipsoid(0.25, 0.12, 0.36)
  ;[-1, 1].forEach((s) => {
    const m = furPart(footGeo, { len: 0.035, density: 64, radius: 0.85, root: PALET.kuningAkar, tip: PALET.kuningUjung, layers: L(12), shared })
    m.position.set(s * 0.4, 0.13, 0.3)
    jeli.add(m); parts.push(m)
  })

  // kaca pembesar di tangan kiri layar (s = -1), muncul pada pose "inspect".
  // Titik asal grup = genggaman tangan. Gagang keluar dari tangan, dan lensa ada di ujung terjauh dari bahu
  // (sumbu -y lokal lengan menjauh dari bahu), jadi lensa menghadap dokumen dan gagang dipegang tangan.
  const mag = new Group()
  {
    const ringMat = new MeshStandardMaterial({ color: 0x0b2a5c, roughness: 0.4 })
    const R = 0.27
    const handleLen = 0.42
    const handle = new Mesh(new CylinderGeometry(0.045, 0.055, handleLen, 12), new MeshStandardMaterial({ color: 0xf6cf3a, roughness: 0.5 }))
    handle.position.set(0, -handleLen / 2, 0) // dari genggaman ke arah luar
    const lensY = -(handleLen + R - 0.03)
    const ring = new Mesh(new TorusGeometry(R, 0.05, 14, 40), ringMat)
    ring.position.set(0, lensY, 0)
    const glass = new Mesh(new CircleGeometry(R - 0.02, 32), new MeshBasicMaterial({ color: 0xbfe8ff, transparent: true, opacity: 0.3, side: DoubleSide }))
    glass.position.set(0, lensY, 0)
    const glare = new Mesh(new CircleGeometry(0.05, 12), new MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.85 }))
    glare.position.set(-0.1, lensY + 0.1, 0.002)
    mag.add(handle, ring, glass, glare)
    mag.position.set(0, -1.1, 0.12)
    mag.rotation.set(0, 0, 0)
    mag.scale.setScalar(0.0001)
    arms[0].add(mag)
  }

  // wajah: mata kecil dan rapat di bagian atas badan seperti acuan, tetapi ceria. Mata bulat berkilau bisa berubah
  // menjadi lengkung "^ ^" saat sangat senang; mulut berupa senyum yang melebar menjadi mulut terbuka; ada pipi merona.
  const eyeMat = new MeshStandardMaterial({ color: 0x0a0f1a, roughness: 0.12, metalness: 0.0 })
  const glintMat = new MeshBasicMaterial({ color: 0xffffff })
  const inkMat = new MeshBasicMaterial({ color: 0x0a0f1a })
  const eyeY = BODY.cy + BODY.sy - 0.23 * 2 * BODY.sy
  const eyes = [-1, 1].map((s) => {
    const g = new Group()
    const open = new Group() // mata bulat
    const ball = new Mesh(new SphereGeometry(0.085, 24, 18), eyeMat)
    ball.scale.set(1, 1.12, 0.7)
    const glint = new Mesh(new SphereGeometry(0.026, 10, 8), glintMat)
    glint.position.set(-0.03, 0.04, 0.05)
    const glint2 = new Mesh(new SphereGeometry(0.012, 8, 6), glintMat)
    glint2.position.set(0.03, -0.03, 0.055)
    open.add(ball, glint, glint2)
    const arc = new Mesh(new TorusGeometry(0.075, 0.016, 8, 24, Math.PI), inkMat) // mata bahagia "^"
    arc.position.set(0, -0.03, 0.04)
    arc.scale.setScalar(0.0001)
    g.add(open, arc)
    g.userData.open = open
    g.userData.arc = arc
    const x = s * 0.31
    g.userData.base = new Vector3(x, eyeY, surfaceZ(x, eyeY) + BODY.furLen * 0.8)
    g.position.copy(g.userData.base)
    jeli.add(g)
    return g
  })
  const mouthY = eyeY - 0.1
  const mouth = new Group()
  const smile = new Mesh(
    new TubeGeometry(new CatmullRomCurve3([new Vector3(-0.1, 0.012, 0), new Vector3(-0.05, -0.024, 0), new Vector3(0, -0.034, 0), new Vector3(0.05, -0.024, 0), new Vector3(0.1, 0.012, 0)]), 28, 0.0115, 8),
    inkMat,
  )
  const openMouth = new Mesh(new CircleGeometry(0.1, 28, Math.PI, Math.PI), inkMat) // setengah lingkaran bawah
  const tongue = new Mesh(new CircleGeometry(0.058, 20, Math.PI, Math.PI), new MeshBasicMaterial({ color: 0xff7f9d }))
  tongue.position.set(0, -0.045, 0.002)
  tongue.scale.set(1, 0.6, 1)
  openMouth.add(tongue)
  openMouth.scale.setScalar(0.0001)
  mouth.add(smile, openMouth)
  mouth.position.set(0, mouthY, surfaceZ(0, mouthY) + BODY.furLen * 0.95)
  jeli.add(mouth)
  const blush = [-1, 1].map((s) => {
    const x = s * 0.52, y = eyeY - 0.13
    const m = new Mesh(new CircleGeometry(0.1, 24), new MeshBasicMaterial({ color: 0xff8fb0, transparent: true, opacity: 0.5, depthWrite: false }))
    m.scale.set(1.35, 0.8, 1)
    m.position.set(x, y, surfaceZ(x, y) + BODY.furLen * 0.55) // ujung bulu sedikit menembus sehingga terlihat menyatu
    m.rotation.y = s * 0.55
    jeli.add(m)
    return m
  })

  // bayangan di lantai
  const shadow = new Mesh(new PlaneGeometry(3.2, 1.6), new MeshBasicMaterial({ map: shadowTexture(), transparent: true, depthWrite: false }))
  shadow.rotation.x = -Math.PI / 2
  shadow.position.set(0.05, 0.005, 0.1)
  root.add(shadow)

  // ---------- keadaan ----------
  const pointer = new Vector2(0, 0) // NDC layar
  const look = new Vector2(0, 0)
  const lookTarget = new Vector2(0, 0)
  let lastPointer = -1e9
  let blinkAt = 1.5, blinkT = -1
  let hopT = -1, nextCheer = 0
  let nextGlance = 2
  let running = false, raf = 0, last = performance.now(), tot = 0
  let motion = !matchMedia('(prefers-reduced-motion: reduce)').matches && !still
  const mq = matchMedia('(prefers-reduced-motion: reduce)')
  const onMq = (e) => { motion = !e.matches && !still; if (!motion) { snapPose(); draw() } else kick() }
  mq.addEventListener('change', onMq)

  const layout = { x: 0, feet: -0.88, scale: 1.1, rotY: 0, shadow: 1, look: [0, 0], alpha: 1, lift: 0 } // sasaran (lift: angkat langsung, tanpa peredaman)
  const cur = { x: 0, feet: -0.88, scale: 0.0001, rotY: 0, shadow: 0, alpha: 1 }               // yang tampil sekarang
  let pose = 'idle'
  const poseCur = { armL: 0.12, armR: 0.12, mag: 0, joy: 0.42 }
  const vel = new Vector3(), prevY = { v: 0 }
  const frames = []
  let slowCount = 0
  let dprCap = quality < 1 ? 1.5 : 2

  // ekspresi: tingkat senang (joy) mengatur mata, mulut, dan pipi; blink menutup mata bulat sesaat
  function applyFace(blink) {
    const j = poseCur.joy
    const arcAmt = MathUtils.smoothstep(j, 0.62, 0.88)
    const openAmt = MathUtils.smoothstep(j, 0.4, 0.85)
    eyes.forEach((e) => {
      const by = Math.max(0.001, Math.max(0.08, blink) * (1 - arcAmt))
      e.userData.open.scale.set(1 + 0.1 * j, by * (1 + 0.08 * j), 1)
      e.userData.arc.scale.setScalar(Math.max(0.0001, arcAmt))
    })
    smile.scale.set(0.85 + 0.4 * j, Math.max(0.0001, (0.7 + 0.9 * j) * (1 - openAmt)), 1)
    openMouth.scale.setScalar(Math.max(0.0001, openAmt))
    blush.forEach((m) => { m.material.opacity = 0.36 + 0.42 * j })
    mouth.position.x = look.x * 0.025
  }

  function snapPose() {
    jeli.position.set(0, 0, 0); jeli.rotation.set(0, 0, 0); jeli.scale.set(1, 1, 1)
    Object.assign(cur, layout)
    const P = POSES[pose]
    poseCur.armL = P.armL; poseCur.armR = P.armR; poseCur.mag = P.mag; poseCur.joy = P.joy
    arms.forEach((a) => { a.rotation.z = a.userData.side * (a.userData.side < 0 ? poseCur.armL : poseCur.armR) })
    mag.scale.setScalar(Math.max(0.0001, poseCur.mag))
    eyes.forEach((e) => e.position.copy(e.userData.base))
    applyFace(1)
    shared.uWind.value.set(0, 0, 0)
    applyRoot()
  }

  const halfH = () => CAM.z * Math.tan((FOV * Math.PI) / 360)
  function applyRoot() {
    const hh = halfH(), hw = hh * camera.aspect
    root.position.set(cur.x * hw, CAM.lookY + (cur.feet + (layout.lift || 0)) * hh - 0.16, 0)
    root.scale.setScalar(Math.max(cur.scale, 0.0001))
    root.rotation.y = cur.rotY
    shadow.material.opacity = cur.shadow
    root.visible = cur.scale > 0.002 && cur.alpha > 0.01
  }

  function size() {
    const w = host.clientWidth || innerWidth, h = host.clientHeight || innerHeight
    renderer.setPixelRatio(Math.min(devicePixelRatio || 1, dprCap))
    renderer.setSize(w, h, false)
    renderer.domElement.style.width = '100%'
    renderer.domElement.style.height = '100%'
    camera.aspect = w / h
    camera.updateProjectionMatrix()
    applyRoot()
  }

  // dipanggil tiap bingkai dengan selisih waktu SEBENARNYA (tanpa batas atas): bila penggambaran lambat, kurangi lapisan
  // bulu dan resolusi dengan cepat (dalam beberapa detik, bukan menunggu ratusan bingkai).
  let warm = 0
  function adapt(raw) {
    if (++warm <= 4) return // bingkai awal ikut menghitung kompilasi shader
    if (import.meta.env.DEV && window.__noAdapt) return // hanya pengembangan: skrip tangkapan layar memotret kualitas penuh
    frames.push(raw)
    const sum = frames.reduce((a, b) => a + b, 0)
    if (frames.length < 24 && sum < 2.5) return
    const avg = sum / frames.length
    frames.length = 0
    if (avg > 0.034 && slowCount < 4) {
      slowCount++
      parts.forEach((p) => { p.geometry.instanceCount = Math.max(5, Math.floor(p.geometry.instanceCount * 0.7)) })
      if (slowCount >= 2 && dprCap > 1) { dprCap = 1; size() }
    }
  }

  const damp = (rate, dt) => 1 - Math.exp(-rate * dt)

  function update(dt) {
    tot += dt
    shared.uTime.value = tot
    const t = tot

    // tata letak: mendekati sasaran dengan peredaman, supaya perpindahan antar bagian terasa mengalir
    const k = damp(6.5, dt)
    cur.x += (layout.x - cur.x) * k
    cur.feet += (layout.feet - cur.feet) * k
    cur.scale += (layout.scale - cur.scale) * damp(6.5, dt)
    cur.rotY += (layout.rotY - cur.rotY) * damp(5, dt)
    cur.shadow += (layout.shadow - cur.shadow) * damp(6, dt)

    // arah pandang: ikut pointer bila baru digerakkan, selain itu menatap sasaran halaman atau melirik acak
    if (performance.now() - lastPointer < 3000) lookTarget.set(MathUtils.clamp((pointer.x - cur.x) * 1.1, -1.2, 1.2), MathUtils.clamp(pointer.y * 0.8, -1, 1))
    else if (layout.look && (layout.look[0] || layout.look[1])) lookTarget.set(layout.look[0], layout.look[1])
    else if (t > nextGlance) { lookTarget.set((Math.random() - 0.5) * 1.2, (Math.random() - 0.5) * 0.5); nextGlance = t + 2 + Math.random() * 3 }
    look.lerp(lookTarget, damp(6, dt))

    // napas
    const breath = Math.sin(t * 1.8) * 0.012
    body.scale.set(1 - breath * 0.5, 1 + breath, 1 - breath * 0.5)

    // sorak: melompat berulang
    const P = POSES[pose]
    if (P.hops && hopT < 0 && t > nextCheer) { hopT = 0; nextCheer = t + 1.15 }

    // lompat
    let y = 0, sq = 0
    if (hopT >= 0) {
      hopT += dt / 0.72
      if (hopT >= 1) hopT = -1
      else {
        y = Math.sin(hopT * Math.PI) * 0.7
        sq = hopT < 0.14 ? -(hopT / 0.14) * 0.1 : hopT > 0.86 ? ((hopT - 0.86) / 0.14) * 0.1 - 0.1 : 0.04
      }
    }
    vel.set(0, (y - prevY.v) / Math.max(dt, 1e-3), 0)
    prevY.v = y
    jeli.position.y = y
    jeli.scale.set(1 - sq * 0.5, 1 + sq, 1 - sq * 0.5)
    shadow.scale.setScalar(1 - Math.min(y, 0.7) * 0.3)

    // badan menoleh dan sedikit miring mengikuti arah pandang
    jeli.rotation.y = MathUtils.lerp(jeli.rotation.y, look.x * 0.3, damp(5, dt))
    jeli.rotation.z = MathUtils.lerp(jeli.rotation.z, -look.x * 0.035 + Math.sin(t * 0.9) * 0.012, damp(4, dt))
    jeli.rotation.x = MathUtils.lerp(jeli.rotation.x, -look.y * 0.05, damp(4, dt))

    // tangan: menuju pose, ditambah ayunan pelan
    poseCur.armL += (P.armL - poseCur.armL) * damp(7, dt)
    poseCur.armR += (P.armR - poseCur.armR) * damp(7, dt)
    poseCur.mag += (P.mag - poseCur.mag) * damp(8, dt)
    poseCur.joy += (Math.max(P.joy, hopT >= 0 ? 0.9 : 0) - poseCur.joy) * damp(8, dt)
    arms.forEach((a) => {
      const s = a.userData.side
      const base = s < 0 ? poseCur.armL : poseCur.armR
      a.rotation.z = s * (base + Math.sin(t * 1.8 + s) * (0.03 + (base > 1 ? 0.05 : 0)))
    })
    mag.scale.setScalar(Math.max(0.0001, poseCur.mag))
    mag.rotation.z = Math.sin(t * 2.2) * 0.08
    horns.forEach((h, i) => { h.rotation.x = Math.sin(t * 2.1 + i * 1.7) * 0.025 })

    // mata
    eyes.forEach((e) => {
      e.position.x = e.userData.base.x + look.x * 0.03
      e.position.y = e.userData.base.y + look.y * 0.02
    })
    if (blinkT < 0 && t > blinkAt) blinkT = 0
    let blink = 1
    if (blinkT >= 0) {
      blinkT += dt / 0.16
      blink = blinkT < 0.5 ? 1 - blinkT * 2 * 0.92 : 0.08 + (blinkT - 0.5) * 2 * 0.92
      if (blinkT >= 1) { blinkT = -1; blink = 1; blinkAt = t + 2.5 + Math.random() * 3.5 }
    }
    applyFace(blink)

    // bulu tertinggal saat badan bergerak
    shared.uWind.value.lerp(new Vector3(-vel.x * 0.02, -vel.y * 0.03, 0), 0.15)
    applyRoot()
  }

  function draw() { renderer.render(scene, camera) }

  function loop(now) {
    raf = 0
    if (!running) return
    const raw = Math.max(0, (now - last) / 1000)
    const dt = Math.min(0.05, raw) // rAF bisa lebih awal dari performance.now() pada bingkai pertama; dt dibatasi agar animasi tidak melompat
    last = now
    if (motion) { update(dt); adapt(raw) }
    draw()
    if (motion) raf = requestAnimationFrame(loop)
    else running = false
  }
  function kick() {
    if (running || document.hidden) return
    running = true
    last = performance.now()
    raf = requestAnimationFrame(loop)
  }

  const ro = new ResizeObserver(() => { size(); draw() })
  ro.observe(host)

  function onMove(e) {
    pointer.set((e.clientX / innerWidth) * 2 - 1, -((e.clientY / innerHeight) * 2 - 1))
    lastPointer = performance.now()
  }
  const hop = () => { if (motion && hopT < 0) hopT = 0 }
  const onVis = () => { if (document.hidden) running = false; else kick() }
  if (!still) addEventListener('pointermove', onMove, { passive: true })
  document.addEventListener('visibilitychange', onVis)

  size()
  snapPose()
  draw()
  kick()
  onReady?.()

  return {
    renderer, scene, camera, draw, hop,
    setLayout(l) {
      Object.assign(layout, l)
      if (!motion) { Object.assign(cur, layout); snapPose(); draw() }
    },
    setPose(name) { if (POSES[name] && pose !== name) { pose = name; if (!motion) { snapPose(); draw() } } },
    // taruh Jeli langsung di tata letak (tanpa peredaman): untuk gambar cadangan dan pengujian
    snap(l) { Object.assign(layout, l); pose = l.pose || pose; snapPose(); draw() },
    debug: () => ({ cur: { ...cur }, layout: { ...layout }, rootPos: root.position.toArray(), rootRot: root.rotation.toArray(), jeliRot: jeli.rotation.toArray(), look: look.toArray(), aspect: camera.aspect, motion }),
    dispose() {
      running = false
      cancelAnimationFrame(raf)
      ro.disconnect()
      removeEventListener('pointermove', onMove)
      document.removeEventListener('visibilitychange', onVis)
      mq.removeEventListener('change', onMq)
      scene.traverse((o) => {
        if (o.geometry) o.geometry.dispose()
        if (o.material) { (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => { m.map?.dispose(); m.dispose() }) }
      })
      renderer.dispose()
      renderer.domElement.remove()
    },
  }
}
