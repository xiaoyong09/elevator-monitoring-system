import { defineStore } from 'pinia'
import { ref } from 'vue'
import { apiClient as api } from '../utils/api'

export const useAssigneeStore = defineStore('assignee', () => {
  const assignees = ref([])
  const loading = ref(false)
  const error = ref(null)

  async function fetchAssignees() {
    loading.value = true
    try {
      const { data } = await api.get('/assignees')
      assignees.value = data
      error.value = null
      return data
    } catch (e) {
      error.value = e.message
      return assignees.value
    } finally {
      loading.value = false
    }
  }

  async function createAssignee(payload) {
    const { data } = await api.post('/assignees', payload)
    assignees.value.push(data)
    return data
  }

  async function updateAssignee(id, payload) {
    const { data } = await api.put(`/assignees/${id}`, payload)
    const index = assignees.value.findIndex((item) => item.id === id)
    if (index !== -1) {
      assignees.value[index] = data
    }
    return data
  }

  function getAssigneeName(id) {
    return assignees.value.find((item) => item.id === id)?.name || '-'
  }

  return {
    assignees,
    loading,
    error,
    fetchAssignees,
    createAssignee,
    updateAssignee,
    getAssigneeName,
  }
})
