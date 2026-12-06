<template>
  <div class="admin-page-header">
    <div class="admin-page-header__main">
      <nav v-if="breadcrumbs && breadcrumbs.length" class="admin-page-header__breadcrumb" aria-label="面包屑导航">
        <template v-for="(crumb, index) in breadcrumbs" :key="index">
          <button
            v-if="crumb.path && index < breadcrumbs.length - 1"
            type="button"
            class="admin-page-header__crumb admin-page-header__crumb--link"
            @click="navigateTo(crumb.path)"
          >
            {{ crumb.label }}
          </button>
          <span v-else class="admin-page-header__crumb admin-page-header__crumb--current">
            {{ crumb.label }}
          </span>
          <span
            v-if="index < breadcrumbs.length - 1"
            class="admin-page-header__crumb-sep"
            aria-hidden="true"
          >/</span>
        </template>
      </nav>
      <p v-if="eyebrow" class="admin-page-header__eyebrow">{{ eyebrow }}</p>
      <h1>{{ title }}</h1>
      <p v-if="subtitle" class="admin-page-header__subtitle">{{ subtitle }}</p>
    </div>
    <div v-if="$slots.actions" class="admin-page-header__actions">
      <slot name="actions" />
    </div>
  </div>
</template>

<script setup>
import { useRouter } from 'vue-router'

const router = useRouter()

defineProps({
  title: {
    type: String,
    required: true,
  },
  subtitle: {
    type: String,
    default: '',
  },
  eyebrow: {
    type: String,
    default: '',
  },
  breadcrumbs: {
    type: Array,
    default: () => [],
  },
})

function navigateTo(path) {
  if (path && router) {
    router.push(path)
  }
}
</script>

<style scoped>
.admin-page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4, 16px);
  padding: 0 0 var(--space-4, 16px);
  border-bottom: 1px solid var(--admin-line-soft, #eaedf2);
  background: transparent;
}

.admin-page-header__main {
  min-width: 0;
  display: grid;
  gap: 4px;
}

.admin-page-header__breadcrumb {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-bottom: 2px;
  flex-wrap: wrap;
}

.admin-page-header__crumb {
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
}

.admin-page-header__crumb--link {
  padding: 0;
  border: none;
  background: none;
  color: var(--admin-muted, #6d8090);
  cursor: pointer;
  transition: color 120ms cubic-bezier(0.16, 1, 0.3, 1);
}

.admin-page-header__crumb--link:hover {
  color: var(--admin-accent, #0a8b9c);
}

.admin-page-header__crumb--current {
  color: var(--admin-text-soft, #4a5a6e);
  font-weight: 600;
}

.admin-page-header__crumb-sep {
  color: var(--admin-muted, #6d8090);
  font-size: 11px;
  user-select: none;
}

.admin-page-header__eyebrow {
  color: var(--admin-accent, #0a8b9c);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
}

.admin-page-header h1 {
  color: var(--admin-text, #1a2332);
  font-size: 20px;
  font-weight: 700;
  line-height: 1.3;
  letter-spacing: -0.01em;
}

.admin-page-header__subtitle {
  color: var(--admin-muted, #6d8090);
  font-size: 12px;
  line-height: 1.4;
}

.admin-page-header__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2, 8px);
  flex-shrink: 0;
}

@media (max-width: 768px) {
  .admin-page-header {
    flex-direction: column;
    align-items: stretch;
  }

  .admin-page-header__actions {
    width: 100%;
    justify-content: flex-start;
  }
}
</style>
