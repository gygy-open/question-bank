<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useData } from 'vitepress'

const canvas = ref<HTMLCanvasElement>()
const { isDark } = useData()

const PHI = (1 + Math.sqrt(5)) / 2
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5))
// Pole of the golden rectangle [0, φ]×[0, 1]. Each Fibonacci square is the previous
// one scaled by 1/φ and turned 90° around it, so the zoom loops seamlessly.
const POLE_X = PHI / (1 + 1 / PHI ** 2)
const POLE_Y = 1 / (1 + 1 / PHI ** 2)

const MOUSE_RADIUS = 160

let ctx: CanvasRenderingContext2D
let width = 0
let height = 0
let frame = 0
let last = 0
let time = 0
let zoom = 0
let rotation = 0
let energy = 0
let still = false
const eye = { x: 0, y: 0 }
const pointer = { x: 0, y: 0, active: false }
let ripples: { x: number; y: number; born: number }[] = []

const palette = () =>
  isDark.value
    ? { main: '68, 214, 214', accent: '150, 130, 255', strength: 1 }
    : { main: '0, 124, 132', accent: '104, 82, 214', strength: 0.75 }

const restingEye = () => ({ x: width * 0.5, y: height * (width < 768 ? 0.32 : 0.4) })

/** Moves the context into the local frame of the i-th square (unit side length). */
function enterSquare(i: number): number {
  const scale = Math.min(width, height) * 0.42 * PHI ** -i
  ctx.translate(eye.x, eye.y)
  ctx.rotate((i * Math.PI) / 2)
  ctx.scale(scale, scale)
  return scale
}

function drawSpiral({ main, accent, strength }: ReturnType<typeof palette>) {
  const shift = zoom % 1
  for (let n = -5; n < 14; n++) {
    const i = n - shift
    ctx.save()
    const scale = enterSquare(i)
    // Fade the outermost squares in so the loop point is invisible.
    const alpha = Math.min(1, Math.max(0, (i + 6) / 3)) * Math.min(1, scale / 30) * strength
    if (scale > 2 && alpha > 0) {
      // Colour follows the square, not the slot, so it does not flip when the loop wraps.
      const color = Math.abs(Math.floor(zoom) - n) % 2 === 0 ? main : accent
      ctx.lineWidth = 1 / scale
      ctx.strokeStyle = `rgba(${color}, ${0.16 * alpha})`
      ctx.strokeRect(-POLE_X, -POLE_Y, 1, 1)

      ctx.beginPath()
      ctx.arc(1 - POLE_X, 1 - POLE_Y, 1, Math.PI, Math.PI * 1.5)
      ctx.lineCap = 'round'
      ctx.lineWidth = 12 / scale
      ctx.strokeStyle = `rgba(${color}, ${0.07 * alpha})`
      ctx.stroke()
      ctx.lineWidth = 1.6 / scale
      ctx.strokeStyle = `rgba(${color}, ${0.6 * alpha})`
      ctx.stroke()
    }
    ctx.restore()
  }
}

/** Sparks travelling along the spiral from its eye outwards. */
function drawSparks({ main, strength }: ReturnType<typeof palette>) {
  const shift = zoom % 1
  for (let s = 0; s < 4; s++) {
    const head = 12 - ((time * 0.9 + s * 4.25) % 17)
    for (let t = 0; t < 16; t++) {
      // Position along the spiral, measured in squares; larger is closer to the eye.
      const position = head + t * 0.045
      const square = Math.floor(position)
      const angle = Math.PI + (1 - (position - square)) * (Math.PI / 2)
      const fade = 1 - t / 16
      ctx.save()
      const scale = enterSquare(square - shift)
      if (scale > 4) {
        ctx.beginPath()
        ctx.arc(
          1 - POLE_X + Math.cos(angle),
          1 - POLE_Y + Math.sin(angle),
          (2.8 * fade) / scale,
          0,
          Math.PI * 2
        )
        ctx.fillStyle = `rgba(${main}, ${fade * 0.9 * strength})`
        ctx.fill()
      }
      ctx.restore()
    }
  }
}

/** Sunflower (golden angle) dot field: its arms follow consecutive Fibonacci numbers. */
function drawField({ main, accent, strength }: ReturnType<typeof palette>) {
  const count = Math.min(1100, Math.round((width * height) / 1400))
  const spread = (Math.hypot(width, height) * 0.62) / Math.sqrt(count)
  ripples = ripples.filter((r) => time - r.born < 2)

  for (let n = 1; n < count; n++) {
    const radius = spread * Math.sqrt(n)
    const angle = n * GOLDEN_ANGLE + rotation
    let x = eye.x + radius * Math.cos(angle)
    let y = eye.y + radius * Math.sin(angle)
    if (x < -60 || x > width + 60 || y < -60 || y > height + 60) continue

    const wave = (0.5 + 0.5 * Math.sin(radius * 0.022 - time * 2.2)) ** 3
    let size = 0.6 + 1.5 * (n / count) + wave * 0.6
    let alpha = 0.2 + wave * 0.5

    if (pointer.active) {
      const dx = x - pointer.x
      const dy = y - pointer.y
      const distance = Math.hypot(dx, dy) || 1
      if (distance < MOUSE_RADIUS) {
        const near = (1 - distance / MOUSE_RADIUS) ** 2
        x += (dx / distance) * near * 46
        y += (dy / distance) * near * 46
        size *= 1 + near * 1.8
        alpha += near * 0.8
      }
    }
    for (const ripple of ripples) {
      const age = time - ripple.born
      const dx = x - ripple.x
      const dy = y - ripple.y
      const distance = Math.hypot(dx, dy) || 1
      const offset = Math.abs(distance - age * 520)
      if (offset < 50) {
        const push = (1 - offset / 50) * (1 - age / 2)
        x += (dx / distance) * push * 22
        y += (dy / distance) * push * 22
        size *= 1 + push
        alpha += push * 0.7
      }
    }

    const color = n % 8 === 0 ? accent : main
    ctx.beginPath()
    ctx.arc(x, y, size, 0, Math.PI * 2)
    ctx.fillStyle = `rgba(${color}, ${Math.min(1, alpha) * strength})`
    ctx.fill()
  }
}

function glow(x: number, y: number, radius: number, color: string, alpha: number) {
  const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius)
  gradient.addColorStop(0, `rgba(${color}, ${alpha})`)
  gradient.addColorStop(1, `rgba(${color}, 0)`)
  ctx.fillStyle = gradient
  ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2)
}

function draw() {
  const colors = palette()
  ctx.clearRect(0, 0, width, height)
  glow(eye.x, eye.y, Math.max(width, height) * 0.45, colors.main, 0.13 * colors.strength)
  if (pointer.active) glow(pointer.x, pointer.y, 260, colors.accent, 0.16 * colors.strength)
  drawField(colors)
  drawSpiral(colors)
  drawSparks(colors)
}

function tick(now: number) {
  const dt = Math.min(0.05, (now - last) / 1000 || 0)
  last = now
  time += dt
  energy *= Math.exp(-dt * 1.8)
  zoom += dt * (0.14 + energy * 0.9)
  rotation += dt * (0.03 + energy * 0.25)

  // The eye of the spiral leans towards the pointer.
  const rest = restingEye()
  const follow = pointer.active ? 0.22 : 0
  const ease = 1 - Math.exp(-dt * 3)
  eye.x += (rest.x + (pointer.x - rest.x) * follow - eye.x) * ease
  eye.y += (rest.y + (pointer.y - rest.y) * follow - eye.y) * ease

  // Dim the background once the reader scrolls into the content.
  canvas.value!.style.opacity = String(1 - Math.min(1, window.scrollY / height) * 0.65)
  draw()
  frame = requestAnimationFrame(tick)
}

function resize() {
  const ratio = Math.min(2, window.devicePixelRatio || 1)
  width = window.innerWidth
  height = window.innerHeight
  canvas.value!.width = width * ratio
  canvas.value!.height = height * ratio
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
  Object.assign(eye, restingEye())
  if (still) draw()
}

function onPointerMove(event: PointerEvent) {
  if (pointer.active) {
    const speed = Math.hypot(event.clientX - pointer.x, event.clientY - pointer.y)
    energy = Math.min(1, energy + speed * 0.0018)
  }
  pointer.x = event.clientX
  pointer.y = event.clientY
  pointer.active = true
}

function onPointerDown(event: PointerEvent) {
  onPointerMove(event)
  ripples.push({ x: event.clientX, y: event.clientY, born: time })
  energy = 1
}

function onPointerLeave() {
  pointer.active = false
}

// Touch pointers have no hover, so lifting the finger ends the interaction.
function onPointerUp(event: PointerEvent) {
  if (event.pointerType !== 'mouse') pointer.active = false
}

onMounted(() => {
  ctx = canvas.value!.getContext('2d')!
  still = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  time = 3
  resize()
  window.addEventListener('resize', resize)
  if (still) return
  window.addEventListener('pointermove', onPointerMove, { passive: true })
  window.addEventListener('pointerdown', onPointerDown, { passive: true })
  window.addEventListener('pointerup', onPointerUp, { passive: true })
  window.addEventListener('pointercancel', onPointerUp, { passive: true })
  document.documentElement.addEventListener('pointerleave', onPointerLeave)
  frame = requestAnimationFrame(tick)
})

watch(isDark, () => still && draw(), { flush: 'post' })

onBeforeUnmount(() => {
  cancelAnimationFrame(frame)
  window.removeEventListener('resize', resize)
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerdown', onPointerDown)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerUp)
  document.documentElement.removeEventListener('pointerleave', onPointerLeave)
})
</script>

<template>
  <canvas ref="canvas" class="qb-spiral" aria-hidden="true" />
</template>

<style scoped>
.qb-spiral {
  position: fixed;
  inset: 0;
  z-index: -1;
  width: 100vw;
  height: 100vh;
  pointer-events: none;
}
</style>
