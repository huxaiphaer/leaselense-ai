import { useCallback, useEffect, useRef, useState } from 'react'

export interface AsyncState<T> {
  data: T | undefined
  error: Error | undefined
  loading: boolean
  reload: () => Promise<void>
  setData: (d: T) => void
}

/** Tiny data hook: runs `fn` whenever `deps` change, keeps the last good data while reloading. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): AsyncState<T> {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<Error>()
  const [loading, setLoading] = useState(true)
  const fnRef = useRef(fn)
  const seq = useRef(0)

  useEffect(() => {
    fnRef.current = fn
  })

  const run = useCallback(async () => {
    const id = ++seq.current
    setLoading(true)
    try {
      const result = await fnRef.current()
      if (id === seq.current) {
        setData(result)
        setError(undefined)
      }
    } catch (e) {
      if (id === seq.current) setError(e instanceof Error ? e : new Error(String(e)))
    } finally {
      if (id === seq.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    // Fetching on dependency change is exactly what this hook is for.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void run()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)

  useEffect(() => {
    const onKey = () => void run()
    window.addEventListener('leaselens:apikey', onKey)
    window.addEventListener('leaselens:data', onKey)
    return () => {
      window.removeEventListener('leaselens:apikey', onKey)
      window.removeEventListener('leaselens:data', onKey)
    }
  }, [run])

  return { data, error, loading, reload: run, setData }
}

/** Tell every mounted page to refetch (e.g. after loading demo data or a review). */
export function notifyDataChanged() {
  window.dispatchEvent(new Event('leaselens:data'))
}
