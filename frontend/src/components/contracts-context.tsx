import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useMatch } from 'react-router'
import { api } from '@/lib/api'
import type { ContractSummary } from '@/lib/types'
import { useAsync } from '@/lib/useAsync'

interface ContractsValue {
  contracts: ContractSummary[] | undefined
  loading: boolean
  error: Error | undefined
  reload: () => Promise<void>
  /** Contract in the URL, or the last one used, or the first one. */
  currentId: string | undefined
  current: ContractSummary | undefined
}

const Ctx = createContext<ContractsValue | null>(null)
const LAST = 'leaselens.lastContract'

export function ContractsProvider({ children }: { children: ReactNode }) {
  const match = useMatch('/contracts/:contractId/*')
  const contractId = match?.params.contractId
  const { data, loading, error, reload } = useAsync(() => api.contracts(), [])
  const [last, setLast] = useState<string | null>(() => {
    try {
      return localStorage.getItem(LAST)
    } catch {
      return null
    }
  })

  if (contractId && contractId !== last) setLast(contractId)

  useEffect(() => {
    if (!contractId) return
    try {
      localStorage.setItem(LAST, contractId)
    } catch {
      /* ignore */
    }
  }, [contractId])

  const value = useMemo<ContractsValue>(() => {
    const list = data
    const pick = contractId ?? (list?.some((c) => c.id === last) ? last! : list?.[0]?.id)
    return {
      contracts: list,
      loading,
      error,
      reload,
      currentId: pick,
      current: list?.find((c) => c.id === pick),
    }
  }, [data, loading, error, reload, contractId, last])

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useContracts(): ContractsValue {
  const v = useContext(Ctx)
  if (!v) throw new Error('useContracts must be used inside ContractsProvider')
  return v
}
