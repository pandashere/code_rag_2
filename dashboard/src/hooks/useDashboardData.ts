import { useEffect, useState } from 'react'
import { apiGet } from '../api/client'

export function useDashboardData<T>(path: string, refreshMs = 30000) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let mounted = true
    const load = async () => {
      try {
        const payload = await apiGet<T>(path)
        if (mounted) {
          setData(payload)
          setError(null)
        }
      } catch (err) {
        if (mounted) {
          setError(err instanceof Error ? err.message : String(err))
        }
      }
    }
    load()
    const interval = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        load()
      }
    }, refreshMs)
    return () => {
      mounted = false
      window.clearInterval(interval)
    }
  }, [path, refreshMs])
  return { data, error }
}
