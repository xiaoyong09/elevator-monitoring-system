// A failed feature request does not prove that the whole backend is down.
export function createBackendHealthVerifier({ probe, unavailable, available, delay = () => new Promise((resolve) => setTimeout(resolve, 750)) }) {
  let pending = null
  let generation = 0
  function recovered() {
    generation += 1
    available()
  }
  function verify(error) {
    if (pending) return pending
    const started = generation
    pending = (async () => {
      for (let attempt = 0; attempt < 2; attempt += 1) {
        try {
          await probe()
          if (started === generation) recovered()
          return
        } catch (_failure) {
          if (started !== generation) return
          if (attempt === 0) await delay()
        }
      }
      if (started === generation) unavailable(error)
    })().finally(() => { pending = null })
    return pending
  }
  return { verify, recovered }
}
