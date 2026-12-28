import { useState } from 'react'
import { Database, Loader2 } from 'lucide-react'
import { Button, type ButtonProps } from '@/components/ui/button'
import { api } from '@/lib/api'
import { notifyDataChanged } from '@/lib/useAsync'

export function LoadDemoButton({ onLoaded, ...props }: ButtonProps & { onLoaded?: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  return (
    <div className="flex flex-col items-center gap-2">
      <Button
        {...props}
        disabled={busy || props.disabled}
        onClick={async () => {
          setBusy(true)
          setError(undefined)
          try {
            await api.loadDemo()
            notifyDataChanged()
            onLoaded?.()
          } catch (e) {
            setError(e instanceof Error ? e.message : String(e))
          } finally {
            setBusy(false)
          }
        }}
      >
        {busy ? <Loader2 className="animate-spin" /> : <Database />}
        {busy ? 'Loading and analysing demo documents…' : 'Load demo data (Berlin Coffee GmbH)'}
      </Button>
      {error && <p className="text-sm text-red-600">{error}</p>}
    </div>
  )
}
