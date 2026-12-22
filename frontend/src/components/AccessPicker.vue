<script setup lang="ts">
import { ref } from 'vue'
import { Shield, Eye, FolderPen, LockOpen, Check, ChevronDown } from '@lucide/vue'
import type { AccessMode } from '../types'

defineProps<{ mode: AccessMode; disabled: boolean }>()
const emit = defineEmits<{ select: [mode: AccessMode] }>()
const dialog = ref<HTMLDialogElement>()
const modes = {
  view: { title: '仅查看', icon: Eye, detail: '超出范围需弹窗授权' },
  workspace: {
    title: '工作区内修改',
    icon: FolderPen,
    detail: '仅允许工作区内修改文件',
  },
  full: { title: '完全访问', icon: LockOpen, detail: '允许修改任意文件并执行命令' },
}
</script>

<template>
  <button
    type="button"
    class="mode-button"
    :class="{ full: mode === 'full' }"
    :disabled="disabled"
    :title="'会话权限 · ' + modes[mode].title"
    aria-haspopup="dialog"
    @click="dialog?.showModal()"
  >
    <component :is="modes[mode].icon" :size="14" />
    <span>{{ modes[mode].title }}</span><ChevronDown :size="12" />
  </button>
  <Teleport to="body">
    <dialog class="app-dialog" ref="dialog" aria-labelledby="mode-heading">
      <h2 id="mode-heading"><Shield :size="18" /> 会话权限</h2>
      <button
        v-for="(item, key) in modes"
        :key="key"
        class="mode-option"
        type="button"
        :disabled="disabled"
        :aria-pressed="mode === key"
        @click="
          () => {
            dialog?.close()
            if (key !== mode) emit('select', key)
          }
        "
      >
        <component :is="item.icon" :size="17" />
        <span
          >{{ item.title }}<small>{{ item.detail }}</small></span
        >
        <Check v-if="mode === key" :size="16" />
      </button>
      <p>申请连接 MCP 始终需要确认。</p>
      <div class="dialog-actions">
        <button class="secondary-button" type="button" @click="dialog?.close()">取消</button>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.app-dialog h2 {
  display: flex;
  align-items: center;
  gap: 8px;
}
.app-dialog p,
.app-dialog .mode-option small {
  color: color-mix(in srgb, var(--ink) 74%, transparent);
}
.mode-button,
.mode-option {
  display: flex;
  align-items: center;
  gap: 5px;
  border: 0;
  background: transparent;
  color: var(--muted);
  padding: 6px;
  border-radius: var(--r-sm);
  font-size: 12px;
  white-space: nowrap;
}
.mode-button.full,
.mode-option[aria-pressed='true'] {
  color: var(--accent);
}
.mode-option {
  width: 100%;
  padding: 12px;
  gap: 12px;
  text-align: left;
  font-size: 14px;
  white-space: normal;
  color: var(--ink);
}
.mode-option span {
  flex: 1;
}
.mode-option small {
  display: block;
  margin-top: 4px;
  color: var(--muted);
  line-height: 1.6;
}
.mode-button:hover,
.mode-option:hover,
.mode-option[aria-pressed='true'] {
  background: color-mix(in srgb, var(--accent) 15%, transparent);
}
@media (max-width: 600px) {
  .mode-button span {
    display: none;
  }
}
</style>
