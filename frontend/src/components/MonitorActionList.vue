<template>
  <div v-if="displayActions.length" :class="['monitor-action-list', { compact }]">
    <button
      v-for="action in displayActions"
      :key="action.key"
      type="button"
      class="monitor-action-list__button"
      :class="{ primary: action.key === primaryAction?.key }"
      @click="$emit('action', action.key)"
    >
      <span>{{ action.label }}</span>
    </button>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  primaryAction: {
    type: Object,
    default: null,
  },
  secondaryActions: {
    type: Array,
    default: () => [],
  },
  compact: {
    type: Boolean,
    default: false,
  },
})

defineEmits(['action'])

const displayActions = computed(() => {
  const actions = []

  if (props.primaryAction?.key) {
    actions.push(props.primaryAction)
  }

  props.secondaryActions.forEach((action) => {
    if (action?.key && !actions.some((item) => item.key === action.key)) {
      actions.push(action)
    }
  })

  return actions
})
</script>

<style scoped>
.monitor-action-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
  gap: 8px;
  min-width: 0;
}

.monitor-action-list.compact {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.monitor-action-list__button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  min-height: 34px;
  padding: 8px 12px;
  border: 1px solid #d7e5f7;
  border-radius: 5px;
  color: #1c3354;
  font-size: 13px;
  font-weight: 700;
  background:
    linear-gradient(90deg, rgba(50, 109, 255, 0.04), transparent),
    #fbfdff;
  cursor: pointer;
  transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
}

.monitor-action-list__button:hover {
  border-color: #25c7ff;
  box-shadow: 0 8px 20px rgba(37, 199, 255, 0.16);
  transform: translateY(-1px);
}

.monitor-action-list__button.primary {
  border-color: #2d8cff;
  color: #ffffff;
  background: linear-gradient(135deg, #326dff, #15b8df);
  box-shadow: 0 12px 26px rgba(50, 109, 255, 0.22);
}

.monitor-action-list__button span {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.monitor-action-list.compact .monitor-action-list__button {
  min-height: 30px;
  padding: 6px 10px;
  font-size: 12px;
}
</style>
