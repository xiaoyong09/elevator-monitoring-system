<template>
  <span class="status-pill" :class="[`status-pill--${tone}`, { 'status-pill--no-dot': !dot, 'status-pill--pulse': pulse }]">
    <span v-if="dot" class="status-pill__dot"></span>
    <slot>{{ label }}</slot>
  </span>
</template>

<script setup>
defineProps({
  label: {
    type: String,
    default: '',
  },
  tone: {
    type: String,
    default: 'blue',
  },
  dot: {
    type: Boolean,
    default: true,
  },
  pulse: {
    type: Boolean,
    default: false,
  },
})
</script>
