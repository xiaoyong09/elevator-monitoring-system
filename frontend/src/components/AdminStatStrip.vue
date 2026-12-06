<template>
  <div class="admin-stat-strip">
    <div
      v-for="item in items"
      :key="item.label"
      class="admin-stat-card"
      :class="`is-${item.tone || 'blue'}`"
      :title="item.hint || item.label"
    >
      <div class="admin-stat-card__accent"></div>
      <div class="admin-stat-card__head">
        <span>{{ item.label }}</span>
        <img v-if="item.icon" class="admin-stat-card__icon" :src="item.icon" alt="" loading="lazy" />
        <i v-else></i>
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
      <div class="admin-stat-card__meter">
        <em :style="{ width: `${normalizePercent(item.percent)}%` }"></em>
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

function normalizePercent(value) {
  const percent = Number(value)
  if (!Number.isFinite(percent)) {
    return 0
  }
  return Math.min(100, Math.max(0, percent))
}
</script>

<style scoped>
.admin-stat-strip {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  align-items: stretch;
  gap: var(--space-2, 8px);
  min-width: 0;
}

.admin-stat-card {
  position: relative;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 4px;
  min-width: 0;
  min-height: 64px;
  padding: 10px 12px 9px;
  overflow: hidden;
  border: 1px solid var(--admin-line, #dfe5ec);
  border-radius: var(--radius-md, 8px);
  background: var(--admin-surface, #ffffff);
  box-shadow: var(--admin-shadow-xs, 0 1px 2px rgba(0,0,0,0.04));
  transition: border-color 180ms cubic-bezier(0.16,1,0.3,1),
              box-shadow 180ms cubic-bezier(0.16,1,0.3,1),
              transform 180ms cubic-bezier(0.16,1,0.3,1);
}

.admin-stat-card:hover {
  border-color: var(--admin-line-strong, #c4cdd6);
  box-shadow: var(--admin-shadow-sm, 0 2px 8px rgba(0,0,0,0.06));
  transform: translateY(-1px);
}

/* 顶部彩色装饰条 */
.admin-stat-card__accent {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: var(--admin-blue, #326dff);
  opacity: 0.7;
  transition: opacity 180ms cubic-bezier(0.16,1,0.3,1);
}

.admin-stat-card:hover .admin-stat-card__accent {
  opacity: 1;
}

.admin-stat-card.is-green .admin-stat-card__accent {
  background: linear-gradient(90deg, #14b8a6, #20d59b);
}

.admin-stat-card.is-amber .admin-stat-card__accent {
  background: linear-gradient(90deg, #f7b955, #ffd166);
}

.admin-stat-card.is-red .admin-stat-card__accent {
  background: linear-gradient(90deg, #ff5d71, #f59e0b);
}

.admin-stat-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2, 8px);
}

.admin-stat-card__head span {
  min-width: 0;
  color: var(--admin-muted, #697b95);
  font-size: 11px;
  font-weight: 600;
  line-height: 1.18;
  letter-spacing: 0.01em;
  white-space: normal;
  overflow-wrap: anywhere;
}

.admin-stat-card__head i {
  flex: 0 0 auto;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--admin-blue, #25c7ff);
}

.admin-stat-card__icon {
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  object-fit: contain;
}

.admin-stat-card__body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: end;
  gap: 4px;
  min-width: 0;
}

.admin-stat-card strong {
  color: var(--admin-text, #10233f);
  font-size: 26px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1;
  letter-spacing: -0.02em;
  white-space: nowrap;
  overflow-wrap: anywhere;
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
  background: var(--admin-blue, #326dff);
  transition: width 380ms cubic-bezier(0.16, 1, 0.3, 1);
}

.admin-stat-card.is-green .admin-stat-card__head i,
.admin-stat-card.is-green .admin-stat-card__meter em {
  background: linear-gradient(90deg, #14b8a6, #20d59b);
}

.admin-stat-card.is-amber .admin-stat-card__head i,
.admin-stat-card.is-amber .admin-stat-card__meter em {
  background: linear-gradient(90deg, #f7b955, #ffd166);
}

.admin-stat-card.is-red .admin-stat-card__head i,
.admin-stat-card.is-red .admin-stat-card__meter em {
  background: linear-gradient(90deg, #ff5d71, #f59e0b);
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
