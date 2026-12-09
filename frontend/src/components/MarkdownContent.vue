<script setup lang="ts">
import { computed } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
const props = defineProps<{ content: string; external?: boolean }>()
const html = computed(() =>
  DOMPurify.sanitize(marked.parse(props.content, { async: false, breaks: true }), {
    USE_PROFILES: { html: true },
    FORBID_ATTR: props.external ? ['style', 'src', 'srcset', 'poster'] : [],
    FORBID_TAGS: [
      'style',
      'form',
      'input',
      ...(props.external ? ['a', 'img', 'audio', 'video', 'source'] : []),
    ],
  }),
)
</script>

<template><div class="markdown-content" v-html="html" /></template>
