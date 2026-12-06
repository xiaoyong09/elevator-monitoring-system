import { describe, expect, it } from 'vitest'

import {
  getCurrentOperatorName,
  setCurrentOperatorName,
} from './operatorSession'

function createMemoryStorage() {
  const state = new Map()
  return {
    getItem(key) {
      return state.has(key) ? state.get(key) : null
    },
    setItem(key, value) {
      state.set(key, String(value))
    },
    removeItem(key) {
      state.delete(key)
    },
  }
}

describe('operator session helpers', () => {
  it('returns a blank operator when storage is empty', () => {
    const storage = createMemoryStorage()

    expect(getCurrentOperatorName(storage)).toBe('')
  })

  it('persists and reads the current operator name', () => {
    const storage = createMemoryStorage()

    setCurrentOperatorName('operator-a', storage)

    expect(getCurrentOperatorName(storage)).toBe('operator-a')
  })

  it('clears the stored operator when given an empty name', () => {
    const storage = createMemoryStorage()
    setCurrentOperatorName('operator-a', storage)

    setCurrentOperatorName('', storage)

    expect(getCurrentOperatorName(storage)).toBe('')
  })
})
