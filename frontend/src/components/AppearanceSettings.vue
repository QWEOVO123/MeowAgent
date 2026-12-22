<script setup lang="ts">
import { ref, watch } from 'vue'
import { Check, Pipette } from '@lucide/vue'
import { DEFAULT_ACCENT, useAppearance } from '../stores/appearance'

const appearance = useAppearance()
const presets = [
  ['Windows 蓝', '#0078d4'],
  ['橙色', DEFAULT_ACCENT],
  ['粉色', '#e34c91'],
  ['紫色', '#8657de'],
  ['青色', '#008f9e'],
  ['绿色', '#208650'],
]
const hex = ref(appearance.accent)
const invalid = ref(false)
watch(() => appearance.accent, resetHex)
function chooseAccent(color: string) {
  appearance.setAccent(color)
  resetHex()
}
function resetHex() {
  hex.value = appearance.accent
  invalid.value = false
}
function applyHex() {
  const value = hex.value.trim().replace(/^#/, '')
  invalid.value = !/^[0-9a-f]{6}$/i.test(value)
  if (!invalid.value) chooseAccent('#' + value)
}
const picker = ref<HTMLInputElement>()
const busy = ref(false)
const error = ref('')

function choose(event: Event) {
  const target = event.target as HTMLInputElement
  const file = target.files?.[0]
  target.value = ''
  if (file) void update(file)
}

async function update(file?: File) {
  error.value = ''
  busy.value = true
  try {
    if (file) await appearance.setBackground(file)
    else await appearance.reset()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '无法加载图片。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="settings-section">
    <div class="section-heading">
      <span class="section-index">02</span>
      <div>
        <h2>外观</h2>
        <p>主题、强调色和背景图会同步到当前账户。</p>
      </div>
    </div>
    <div class="appearance-theme">
      <span>主题</span>
      <div class="theme-switch" role="group" aria-label="主题">
        <button
          type="button"
          :aria-pressed="appearance.theme === 'light'"
          @click="appearance.setTheme('light')"
        >
          浅色
        </button>
        <button
          type="button"
          :aria-pressed="appearance.theme === 'dark'"
          @click="appearance.setTheme('dark')"
        >
          深色
        </button>
      </div>
    </div>
    <div class="accent-row" role="group" aria-label="强调色">
      <span>强调色</span>
      <div class="swatches">
        <button
          v-for="[name, color] in presets"
          :key="color"
          type="button"
          class="swatch"
          :title="name"
          :aria-label="name"
          :aria-pressed="appearance.accent === color"
          :style="{ backgroundColor: color }"
          @click="chooseAccent(color)"
        >
          <Check v-if="appearance.accent === color" :size="16" :stroke-width="3" />
        </button>
      </div>
      <div class="custom-color">
        <label title="自定义强调色">
          <Pipette :size="15" />
          <input
            type="color"
            aria-label="自定义强调色"
            :value="appearance.accent"
            @change="chooseAccent(($event.target as HTMLInputElement).value)"
          />
        </label>
        <input
          v-model="hex"
          aria-label="强调色色值"
          :aria-invalid="invalid"
          maxlength="7"
          spellcheck="false"
          @input="invalid = false"
          @change="applyHex"
          @keydown.enter.prevent="applyHex"
          @keydown.esc="resetHex"
        />
      </div>
      <button type="button" class="subtle-button" @click="chooseAccent(DEFAULT_ACCENT)">
        恢复默认色
      </button>
    </div>
    <p v-if="invalid" role="alert" class="error-banner">请输入六位十六进制色值，例如 #0078D4。</p>
    <div class="appearance-control">
      <div class="wallpaper-preview">
        <img v-if="appearance.background" :src="appearance.background" alt="当前背景预览" />
        <span v-else>无背景图</span>
      </div>
      <div class="appearance-actions">
        <input
          ref="picker"
          hidden
          type="file"
          accept="image/jpeg,image/png,image/webp"
          @change="choose"
        />
        <button type="button" class="secondary-button" :disabled="busy" @click="picker?.click()">
          {{ busy ? '处理中…' : '选择背景图片' }}
        </button>
        <button
          v-if="appearance.background"
          type="button"
          class="secondary-button"
          :disabled="busy"
          @click="update()"
        >
          恢复默认
        </button>
      </div>
    </div>
    <p v-if="error" class="error-banner" role="alert">{{ error }}</p>
  </section>
</template>

<style scoped>
.accent-row,
.swatches,
.custom-color {
  display: flex;
  align-items: center;
  gap: 12px;
}
.accent-row {
  flex-wrap: wrap;
  color: var(--muted);
  font-size: 12px;
}
.swatch {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  color: white;
}
.swatch[aria-pressed='true'] {
  outline: 2px solid var(--ink);
  outline-offset: 3px;
}
.swatch:focus-visible,
.custom-color:focus-within {
  outline: 2px solid var(--accent);
  outline-offset: 3px;
}
.custom-color {
  gap: 0;
  background: var(--paper);
  border: 1px solid var(--line-strong);
  border-radius: var(--r-sm);
}
.custom-color label {
  position: relative;
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  color: var(--accent);
}
input[type='color'] {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
}
.custom-color > input {
  width: 9ch;
  padding: 0;
  font: 12px var(--font-mono);
  background: transparent;
  color: var(--ink);
  border: 0;
  outline: none;
  text-transform: uppercase;
}
</style>
