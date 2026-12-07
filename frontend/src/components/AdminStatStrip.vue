<template>
  <div class="admin-stat-strip">
    <div
      v-for="item in items"
      :key="item.label"
      class="admin-stat-card"
      :class="[`is-${item.tone || 'blue'}`, { 'is-zero': isZeroValue(item.value) }]"
      :title="item.hint || item.label"
    >
      <div class="admin-stat-card__head">
        <span>{{ item.label }}</span>
        <span
          v-if="item.icon"
          class="admin-stat-card__icon"
          :class="`is-${item.tone || 'blue'}`"
          aria-hidden="true"
        >
          <img v-if="typeof item.icon === 'string'" :src="item.icon" alt="" loading="lazy" />
          <component :is="item.icon" v-else :size="16" :stroke-width="1.9" />
        </span>
      </div>
      <div class="admin-stat-card__body">
        <strong>{{ item.value }}</strong>
        <div v-if="item.trend" class="admin-stat-card__trend" :class="`is-${item.trend.direction || 'flat'}`">
          <svg v-if="item.trend.direction === 'up'" width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <path d="M4 10L8 6L12 10" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <svg v-else-if="item.trend.direction === 'down'" width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <path d="M4 6L8 10L12 6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          <svg v-else width="12" height="12" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <path d="M4 8H12" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
          </svg>
          <em>{{ item.trend.value }}</em>
          <small v-if="item.trendLabel">{{ item.trendLabel }}</small>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  items: {
    type: Array,
    default: () => [],
  },
})

function isZeroValue(val) {
  return /^0(?:\.0+)?(?:\/0|%)?$/.test(String(val ?? '').trim())
}
</script>

<style scoped>
.admin-stat-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  align-items: stretch;
  gap: var(--space-3, 12px);
  min-width: 0;
}

.admin-stat-card {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  gap: 6px;
  min-width: 0;
  min-height: 68px;
  padding: 16px 18px;
  overflow: hidden;
  border: 1px solid var(--admin-line, #e2e8f0);
  border-radius: var(--radius-md, 12px);
  background: var(--admin-surface, #ffffff);
  box-shadow: var(--admin-shadow-sm, 0 1px 3px rgba(15, 23, 42, 0.05));
  transition: border-color 180ms cubic-bezier(0.16, 1, 0.3, 1),
              box-shadow 180ms cubic-bezier(0.16, 1, 0.3, 1),
              transform 180ms cubic-bezier(0.16, 1, 0.3, 1);
}

.admin-stat-card:hover {
  transform: translateY(-1px);
  border-color: var(--admin-line-strong, #cbd5e1);
  box-shadow: var(--admin-shadow-md, 0 4px 16px rgba(15, 23, 42, 0.08));
}

.admin-stat-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2, 8px);
}

.admin-stat-card__head span {
  min-width: 0;
  color: var(--admin-muted, #7f97aa);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.25;
  letter-spacing: 0.01em;
  white-space: normal;
  overflow-wrap: anywhere;
}

.admin-stat-card__head i {
  flex: 0 0 auto;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--admin-accent, #ffb000);
}

.admin-stat-card__icon {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border: 1px solid color-mix(in srgb, var(--admin-accent, #2563eb) 22%, var(--admin-line, #e2e8f0));
  border-radius: 8px;
  color: var(--admin-accent, #2563eb);
  background: color-mix(in srgb, var(--admin-accent, #2563eb) 10%, transparent);
  transition: transform 180ms cubic-bezier(0.16, 1, 0.3, 1),
              border-color 180ms cubic-bezier(0.16, 1, 0.3, 1),
              background 180ms cubic-bezier(0.16, 1, 0.3, 1);
}

.admin-stat-card__icon img {
  width: 18px;
  height: 18px;
  object-fit: contain;
}

.admin-stat-card__icon.is-green {
  border-color: color-mix(in srgb, var(--admin-green, #0f9b6e) 26%, var(--admin-line, #e2e8f0));
  color: var(--admin-green, #0f9b6e);
  background: color-mix(in srgb, var(--admin-green, #0f9b6e) 11%, transparent);
}

.admin-stat-card__icon.is-amber {
  border-color: color-mix(in srgb, var(--admin-amber, #c97f17) 26%, var(--admin-line, #e2e8f0));
  color: var(--admin-amber, #c97f17);
  background: color-mix(in srgb, var(--admin-amber, #c97f17) 12%, transparent);
}

.admin-stat-card__icon.is-red {
  border-color: color-mix(in srgb, var(--admin-red, #d4485a) 26%, var(--admin-line, #e2e8f0));
  color: var(--admin-red, #d4485a);
  background: color-mix(in srgb, var(--admin-red, #d4485a) 11%, transparent);
}

.admin-stat-card:hover .admin-stat-card__icon {
  transform: scale(1.04);
}

.admin-stat-card__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: end;
  gap: 4px;
  min-width: 0;
}

.admin-stat-card strong {
  color: var(--admin-text, #edf5fb);
  font-family: var(--admin-font-mono, monospace);
  font-size: 26px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
  letter-spacing: -0.025em;
  white-space: nowrap;
  overflow-wrap: anywhere;
}

.admin-stat-card.is-green strong {
  color: var(--admin-green, #35c78e);
}

.admin-stat-card.is-amber strong {
  color: var(--admin-amber, #f0af4c);
}

.admin-stat-card.is-red strong {
  color: var(--admin-red, #f16b78);
}

.admin-stat-card.is-zero strong {
  color: var(--admin-text-soft, #bdcbd8);
}

/* 趋势指示器 */
.admin-stat-card__trend {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.2;
}

.admin-stat-card__trend em {
  font-style: normal;
  font-variant-numeric: tabular-nums;
}

.admin-stat-card__trend small {
  color: var(--admin-muted, #697b95);
  font-size: 10px;
  font-weight: 500;
}

.admin-stat-card__trend.is-up {
  color: var(--admin-green, #0f9b6e);
}

.admin-stat-card__trend.is-down {
  color: var(--admin-red, #d4485a);
}

.admin-stat-card__trend.is-flat {
  color: var(--admin-muted, #697b95);
}

.admin-stat-card__meter {
  height: 3px;
  overflow: hidden;
  border-radius: 999px;
  background: color-mix(in srgb, var(--admin-muted, #697b95) 12%, transparent);
}

.admin-stat-card__meter em {
  display: block;
  height: 100%;
  min-width: 0;
  border-radius: inherit;
  background: var(--admin-accent, #ffb000);
  transition: width 380ms cubic-bezier(0.16, 1, 0.3, 1);
}

.admin-stat-card.is-green .admin-stat-card__head i,
.admin-stat-card.is-green .admin-stat-card__meter em {
  background: var(--admin-green, #62d68f);
}

.admin-stat-card.is-amber .admin-stat-card__head i,
.admin-stat-card.is-amber .admin-stat-card__meter em {
  background: var(--admin-amber, #ffb000);
}

.admin-stat-card.is-red .admin-stat-card__head i,
.admin-stat-card.is-red .admin-stat-card__meter em {
  background: var(--admin-red, #ff4b3a);
}

@media (max-width: 760px) {
  .admin-stat-card {
    min-height: 60px;
    padding: 9px 10px 8px;
  }

  .admin-stat-card strong {
    font-size: 22px;
  }
}

@media (max-width: 520px) {
  .admin-stat-strip {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--space-2, 8px);
  }

  .admin-stat-card {
    min-height: 56px;
  }

  .admin-stat-card__head span {
    font-size: 11px;
  }

  .admin-stat-card__icon {
    width: 26px;
    height: 26px;
  }

  .admin-stat-card strong {
    font-size: 20px;
  }
}
</style>
