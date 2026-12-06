<template>
  <section class="tech-panel" :class="[`tech-panel--${tone}`, { 'tech-panel--compact': compact }]">
    <header v-if="title || $slots.actions" class="tech-panel__header">
      <div>
        <p v-if="eyebrow" class="tech-panel__eyebrow">{{ eyebrow }}</p>
        <h3 v-if="title" class="tech-panel__title">{{ title }}</h3>
      </div>
      <div v-if="$slots.actions" class="tech-panel__actions">
        <slot name="actions" />
      </div>
    </header>
    <div class="tech-panel__body">
      <slot />
    </div>
  </section>
</template>

<script setup>
defineProps({
  title: {
    type: String,
    default: '',
  },
  eyebrow: {
    type: String,
    default: '',
  },
  tone: {
    type: String,
    default: 'blue',
  },
  compact: {
    type: Boolean,
    default: false,
  },
})
</script>
