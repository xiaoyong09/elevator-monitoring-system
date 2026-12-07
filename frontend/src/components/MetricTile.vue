<template>
  <button
    v-if="interactive"
    class="metric-tile metric-tile--button"
    :class="`metric-tile--${tone}`"
    type="button"
    @click="$emit('click')"
  >
    <slot name="backdrop" />
    <span class="metric-tile__label">{{ label }}</span>
    <strong class="metric-tile__value">{{ value }}</strong>
    <span v-if="hint" class="metric-tile__hint">{{ hint }}</span>
  </button>
  <div v-else class="metric-tile" :class="`metric-tile--${tone}`">
    <slot name="backdrop" />
    <span class="metric-tile__label">{{ label }}</span>
    <strong class="metric-tile__value">{{ value }}</strong>
    <span v-if="hint" class="metric-tile__hint">{{ hint }}</span>
  </div>
</template>

<script setup>
defineEmits(['click'])

defineProps({
  label: {
    type: String,
    required: true,
  },
  value: {
    type: [String, Number],
    required: true,
  },
  hint: {
    type: String,
    default: '',
  },
  tone: {
    type: String,
    default: 'blue',
  },
  interactive: {
    type: Boolean,
    default: false,
  },
})
</script>
