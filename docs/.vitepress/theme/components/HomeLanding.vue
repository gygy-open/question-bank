<!-- Landing page of the docs site. All copy lives in the frontmatter of index.md / en/index.md. -->
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useData, withBase } from 'vitepress'
import SpiralBackground from './SpiralBackground.vue'
import {
  RELEASES_URL,
  detectMacArch,
  detectPlatform,
  fetchLatestRelease,
  type AssetKey,
  type Platform,
  type Release
} from '../download'

const { frontmatter } = useData()
const landing = computed(() => frontmatter.value.landing)
const copy = computed(() => landing.value.download)

const platform = ref<Platform>()
const macArch = ref<'macArm' | 'macIntel'>('macArm')
const release = ref<Release | null>(null)
const screen = ref(0)

const assetKey = computed<AssetKey | undefined>(() => {
  if (platform.value === 'windows') return 'windows'
  if (platform.value === 'macos') return macArch.value
  return undefined
})

const assetUrl = (key: AssetKey) => release.value?.assets[key]?.url ?? RELEASES_URL

function assetMeta(key: AssetKey): string {
  const asset = release.value?.assets[key]
  return asset ? `${release.value!.version} · ${Math.round(asset.size / 1024 / 1024)} MB` : ''
}

const primary = computed(() => {
  const key = assetKey.value
  if (key) {
    const requirement = key === 'windows' ? copy.value.windowsReq : copy.value.macReq
    return {
      label: copy.value[key],
      href: assetUrl(key),
      note: [assetMeta(key), requirement].filter(Boolean).join(' · ')
    }
  }
  if (platform.value === 'linux') {
    return {
      label: copy.value.linux,
      href: withBase(copy.value.serverLink),
      note: copy.value.linuxNote
    }
  }
  if (platform.value === 'mobile') {
    return { label: copy.value.mobile, href: '#download', note: copy.value.mobileNote }
  }
  // Server render, before the device is known.
  return { label: copy.value.generic, href: RELEASES_URL, note: '' }
})

const otherMac = computed(() => (macArch.value === 'macArm' ? 'macIntel' : 'macArm'))

const desktopCards = computed(() =>
  (['windows', 'macArm', 'macIntel'] as const).map((key) => ({
    key,
    ...landing.value.platforms[key],
    href: assetUrl(key),
    meta: assetMeta(key)
  }))
)

function spotlight(event: PointerEvent) {
  const el = event.currentTarget as HTMLElement
  const box = el.getBoundingClientRect()
  el.style.setProperty('--mx', `${event.clientX - box.left}px`)
  el.style.setProperty('--my', `${event.clientY - box.top}px`)
}

function tilt(event: PointerEvent) {
  if (event.pointerType !== 'mouse') return
  const el = event.currentTarget as HTMLElement
  const box = el.getBoundingClientRect()
  el.style.setProperty('--ry', `${((event.clientX - box.left) / box.width - 0.5) * 6}deg`)
  el.style.setProperty('--rx', `${(0.5 - (event.clientY - box.top) / box.height) * 6}deg`)
}

function untilt(event: PointerEvent) {
  const el = event.currentTarget as HTMLElement
  el.style.removeProperty('--rx')
  el.style.removeProperty('--ry')
}

onMounted(async () => {
  const detected = detectPlatform(navigator.userAgent, navigator.maxTouchPoints)
  if (detected === 'macos') macArch.value = await detectMacArch()
  platform.value = detected
  release.value = await fetchLatestRelease()
})
</script>

<template>
  <div class="qb-landing">
    <SpiralBackground />

    <section class="qb-hero">
      <p class="qb-badge"><span class="qb-dot" />{{ landing.badge }}</p>
      <h1 class="qb-title">
        {{ landing.title }}
        <span class="qb-gradient">{{ landing.highlight }}</span>
      </h1>
      <p class="qb-tagline">{{ landing.tagline }}</p>

      <div class="qb-actions">
        <a class="qb-button qb-primary" :href="primary.href">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M12 4v11m0 0 5-5m-5 5-5-5M5 20h14" />
          </svg>
          {{ primary.label }}
        </a>
        <a
          v-if="platform !== 'linux'"
          class="qb-button qb-secondary"
          :href="withBase(copy.serverLink)"
        >
          {{ copy.server }}
        </a>
      </div>

      <div class="qb-note">
        <p>{{ primary.note }}</p>
        <p>
          <template v-if="platform === 'macos'">
            <a :href="assetUrl(otherMac)">
              {{ otherMac === 'macIntel' ? copy.switchToIntel : copy.switchToArm }}
            </a>
            <a :href="withBase(copy.macHelpLink)">{{ copy.macHelp }}</a>
          </template>
          <a href="#download">{{ copy.all }}</a>
        </p>
      </div>

      <div class="qb-showcase">
        <div class="qb-tabs">
          <button
            v-for="(item, index) in landing.screens"
            :key="item.src"
            type="button"
            :class="{ active: screen === index }"
            :aria-pressed="screen === index"
            @click="screen = index"
          >
            {{ item.label }}
          </button>
        </div>
        <div class="qb-window" @pointermove="tilt" @pointerleave="untilt">
          <div class="qb-window-bar" aria-hidden="true"><i /><i /><i /></div>
          <img :src="withBase(landing.screens[screen].src)" :alt="landing.screens[screen].label" />
        </div>
      </div>
    </section>

    <section class="qb-section">
      <h2>{{ landing.featuresTitle }}</h2>
      <div class="qb-grid">
        <a
          v-for="(feature, index) in landing.features"
          :key="feature.title"
          class="qb-card"
          :href="withBase(feature.link)"
          @pointermove="spotlight"
        >
          <span class="qb-index" aria-hidden="true">{{ [1, 2, 3, 5, 8, 13][index] }}</span>
          <h3>{{ feature.title }}</h3>
          <p>{{ feature.details }}</p>
        </a>
      </div>
    </section>

    <section id="download" class="qb-section">
      <h2>{{ landing.downloadTitle }}</h2>
      <p class="qb-subtitle">
        {{ landing.downloadSubtitle }}
        <a :href="withBase(landing.compare.link)">{{ landing.compare.text }}</a>
      </p>
      <div class="qb-grid">
        <a
          v-for="mode in landing.modes"
          :key="mode.name"
          class="qb-card"
          :href="withBase(mode.link)"
          @pointermove="spotlight"
        >
          <span class="qb-kind">{{ mode.kind }}</span>
          <h3>{{ mode.name }}</h3>
          <p class="qb-meta">{{ mode.details }}</p>
          <strong>{{ mode.action }} →</strong>
        </a>
      </div>

      <h3 id="desktop" class="qb-subhead">{{ landing.platformsTitle }}</h3>
      <div class="qb-grid qb-platforms">
        <a
          v-for="card in desktopCards"
          :key="card.key"
          class="qb-card"
          :class="{ recommended: assetKey === card.key }"
          :href="card.href"
          @pointermove="spotlight"
        >
          <span v-if="assetKey === card.key" class="qb-tag">{{ copy.recommended }}</span>
          <h3>{{ card.name }}</h3>
          <p>{{ card.requirement }}</p>
          <p class="qb-meta">{{ card.meta }}</p>
          <strong>{{ copy.action }} ↓</strong>
        </a>
      </div>
    </section>
  </div>
</template>

<style scoped>
.qb-landing {
  --qb-main: #007c84;
  --qb-main-hover: #00666d;
  --qb-on-main: #ffffff;
  --qb-accent: #6852d6;
  --qb-surface: rgba(255, 255, 255, 0.68);
  --qb-border: rgba(0, 124, 132, 0.18);
  padding: 0 24px;
}

.dark .qb-landing {
  --qb-main: #44d6d6;
  --qb-main-hover: #6fe3e3;
  --qb-on-main: #062527;
  --qb-accent: #9682ff;
  --qb-surface: rgba(32, 34, 40, 0.62);
  --qb-border: rgba(68, 214, 214, 0.18);
}

.qb-hero {
  display: flex;
  flex-direction: column;
  align-items: center;
  max-width: 1080px;
  margin: 0 auto;
  padding-top: 72px;
  text-align: center;
}

.qb-hero > * {
  animation: qb-rise 0.8s cubic-bezier(0.22, 1, 0.36, 1) backwards;
}

.qb-hero > :nth-child(2) { animation-delay: 0.08s; }
.qb-hero > :nth-child(3) { animation-delay: 0.16s; }
.qb-hero > :nth-child(4) { animation-delay: 0.24s; }
.qb-hero > :nth-child(5) { animation-delay: 0.3s; }
.qb-hero > :nth-child(6) { animation-delay: 0.4s; }

@keyframes qb-rise {
  from { opacity: 0; transform: translateY(24px); }
}

.qb-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 16px;
  border: 1px solid var(--qb-border);
  border-radius: 999px;
  background: var(--qb-surface);
  backdrop-filter: blur(8px);
  color: var(--vp-c-text-2);
  font-size: 13px;
}

.qb-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--qb-main);
  box-shadow: 0 0 10px 2px var(--qb-main);
}

.qb-title {
  margin-top: 28px;
  font-size: clamp(40px, 7.5vw, 76px);
  font-weight: 800;
  line-height: 1.12;
  letter-spacing: -0.02em;
  text-shadow: 0 0 24px var(--vp-c-bg), 0 0 8px var(--vp-c-bg);
}

.qb-gradient {
  display: block;
  padding-bottom: 4px;
  background: linear-gradient(100deg, var(--qb-main), var(--qb-accent), var(--qb-main));
  background-size: 200% 100%;
  background-clip: text;
  -webkit-background-clip: text;
  color: transparent;
  text-shadow: none;
  animation: qb-shimmer 7s linear infinite;
}

@keyframes qb-shimmer {
  to { background-position: -200% 0; }
}

.qb-tagline {
  max-width: 620px;
  margin-top: 20px;
  color: var(--vp-c-text-2);
  font-size: clamp(16px, 2.2vw, 20px);
  line-height: 1.7;
  text-shadow: 0 0 12px var(--vp-c-bg), 0 0 4px var(--vp-c-bg);
}

.qb-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 14px;
  margin-top: 36px;
}

.qb-button {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 14px 30px;
  border-radius: 999px;
  font-weight: 600;
  transition: transform 0.25s, box-shadow 0.25s, background-color 0.25s;
}

.qb-button:hover {
  transform: translateY(-2px);
}

.qb-button svg {
  width: 20px;
  height: 20px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2.2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.qb-primary {
  background: var(--qb-main);
  color: var(--qb-on-main);
  box-shadow: 0 8px 32px -8px var(--qb-main);
}

.qb-primary:hover {
  background: var(--qb-main-hover);
  box-shadow: 0 12px 44px -6px var(--qb-main);
}

.qb-secondary {
  border: 1px solid var(--qb-border);
  background: var(--qb-surface);
  backdrop-filter: blur(8px);
}

.qb-secondary:hover {
  box-shadow: 0 8px 28px -12px var(--qb-main);
}

.qb-note {
  min-height: 60px;
  margin-top: 16px;
  color: var(--vp-c-text-2);
  font-size: 13px;
  line-height: 1.8;
  text-shadow: 0 0 8px var(--vp-c-bg);
}

.qb-note a {
  display: inline-block;
  margin: 0 8px;
  color: var(--qb-main);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.qb-showcase {
  width: 100%;
  margin-top: 56px;
  perspective: 1400px;
}

.qb-tabs {
  display: inline-flex;
  gap: 4px;
  margin-bottom: 18px;
  padding: 4px;
  border: 1px solid var(--qb-border);
  border-radius: 999px;
  background: var(--qb-surface);
  backdrop-filter: blur(8px);
}

.qb-tabs button {
  padding: 4px 18px;
  border-radius: 999px;
  color: var(--vp-c-text-2);
  font-size: 14px;
}

.qb-tabs button.active {
  background: var(--qb-main);
  color: var(--qb-on-main);
}

.qb-window {
  overflow: hidden;
  border: 1px solid var(--qb-border);
  border-radius: 14px;
  background: var(--vp-c-bg-soft);
  box-shadow: 0 30px 80px -30px var(--qb-main);
  transform: rotateX(var(--rx, 0deg)) rotateY(var(--ry, 0deg));
  transition: transform 0.2s ease-out;
}

.qb-window-bar {
  display: flex;
  gap: 7px;
  padding: 11px 14px;
}

.qb-window-bar i {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: var(--vp-c-divider);
}

.qb-window img {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 10;
  object-fit: cover;
  object-position: top;
}

.qb-section {
  max-width: 1080px;
  margin: 0 auto;
  padding-top: 112px;
  scroll-margin-top: var(--vp-nav-height);
}

.qb-section h2 {
  font-size: clamp(26px, 4vw, 36px);
  font-weight: 700;
  line-height: 1.3;
  text-align: center;
}

.qb-subtitle {
  margin-top: 10px;
  color: var(--vp-c-text-2);
  text-align: center;
}

.qb-subtitle a {
  display: inline-block;
  margin-left: 8px;
  color: var(--qb-main);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.qb-subhead {
  margin-top: 56px;
  scroll-margin-top: calc(var(--vp-nav-height) + 24px);
  font-size: 18px;
  font-weight: 650;
  text-align: center;
}

.qb-subhead + .qb-grid {
  margin-top: 20px;
}

.qb-kind {
  align-self: flex-start;
  margin-bottom: 14px;
  padding: 0 10px;
  border: 1px solid var(--qb-border);
  border-radius: 999px;
  color: var(--qb-main);
  font-size: 12px;
}

.qb-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
  margin-top: 40px;
}

.qb-platforms {
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
}

/* Leaves room for the "for your device" tag above the heading. */
.qb-platforms .qb-card {
  padding-top: 44px;
}

.qb-card {
  position: relative;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 26px;
  border: 1px solid var(--qb-border);
  border-radius: 16px;
  background: var(--qb-surface);
  backdrop-filter: blur(10px);
  transition: transform 0.25s, border-color 0.25s;
}

.qb-card::before {
  content: '';
  position: absolute;
  inset: 0;
  background: radial-gradient(240px circle at var(--mx, 50%) var(--my, 50%), var(--qb-main), transparent 70%);
  opacity: 0;
  transition: opacity 0.3s;
  pointer-events: none;
}

.qb-card:hover {
  border-color: var(--qb-main);
  transform: translateY(-4px);
}

.qb-card:hover::before {
  opacity: 0.12;
}

.qb-card h3 {
  font-size: 18px;
  font-weight: 650;
}

.qb-card p {
  margin-top: 8px;
  color: var(--vp-c-text-2);
  font-size: 14px;
  line-height: 1.7;
}

.qb-card .qb-meta {
  flex: 1;
  min-height: 24px;
  font-variant-numeric: tabular-nums;
}

.qb-card strong {
  margin-top: 12px;
  color: var(--qb-main);
  font-size: 14px;
}

.qb-card.recommended {
  border-color: var(--qb-main);
  box-shadow: 0 16px 48px -24px var(--qb-main);
}

.qb-tag {
  position: absolute;
  top: 12px;
  right: 12px;
  padding: 0 10px;
  border-radius: 999px;
  background: var(--qb-main);
  color: var(--qb-on-main);
  font-size: 12px;
}

.qb-index {
  margin-bottom: 14px;
  color: var(--qb-main);
  font-family: var(--vp-font-family-mono);
  font-size: 22px;
  opacity: 0.8;
}

@media (prefers-reduced-motion: reduce) {
  .qb-hero > *,
  .qb-gradient {
    animation: none;
  }

  .qb-window {
    transform: none;
  }
}
</style>
