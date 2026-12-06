<template>
  <div class="screen-frame">
    <div class="screen-frame__top">
      <div class="screen-frame__left">
        <slot name="left" />
      </div>
      <div class="screen-frame__title">
        <div class="screen-frame__line"></div>
        <h1>{{ title }}</h1>
        <p v-if="subtitle">{{ subtitle }}</p>
      </div>
      <div class="screen-frame__right">
        <slot name="actions" />
      </div>
    </div>
    <main class="screen-frame__main">
      <slot />
    </main>
  </div>
</template>

<script setup>
defineProps({
  title: {
    type: String,
    required: true,
  },
  subtitle: {
    type: String,
    default: '',
  },
})
</script>
