import { useEffect, useState, type ReactNode } from 'react'
import { Bot, KeyRound, Settings } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { api, DEFAULT_API_KEY, getApiKey, setApiKey } from '@/lib/api'

type Health = Awaited<ReturnType<typeof api.health>>

export function SettingsDialog({ trigger }: { trigger?: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [key, setKey] = useState(getApiKey)
  const [health, setHealth] = useState<Health>()

  useEffect(() => {
    if (!open) return
    let alive = true
    api.health().then((h) => alive && setHealth(h))
    return () => {
      alive = false
    }
  }, [open])

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o)
        if (o) setKey(getApiKey())
      }}
    >
      <DialogTrigger asChild>
        {trigger ?? (
          <Button variant="ghost" size="icon" aria-label="Settings">
            <Settings />
          </Button>
        )}
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Settings</DialogTitle>
          <DialogDescription>Connection to the LeaseLens API. The key is stored only in this browser.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            setApiKey(key === DEFAULT_API_KEY ? null : key)
            setOpen(false)
          }}
        >
          <label className="block space-y-1.5">
            <span className="flex items-center gap-1.5 text-sm font-medium text-navy-900">
              <KeyRound className="size-4 text-slate-400" /> API key (X-API-Key)
            </span>
            <Input value={key} onChange={(e) => setKey(e.target.value)} autoComplete="off" spellCheck={false} className="font-mono" />
            <span className="block text-xs text-slate-500">
              Default: <code className="font-mono">{DEFAULT_API_KEY}</code>
            </span>
          </label>
          <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
            <Bot className="size-4 text-slate-500" />
            <span className="text-slate-600">Backend:</span>
            {health === undefined ? (
              <span className="text-slate-400">checking…</span>
            ) : health === null ? (
              <Badge variant="danger">Unreachable</Badge>
            ) : (
              <>
                <Badge variant="success">Online</Badge>
                <Badge variant={health.llm_enabled ? 'violet' : 'secondary'}>
                  {health.llm_enabled ? `LLM: ${health.model ?? 'enabled'}` : 'Deterministic mode (no LLM)'}
                </Badge>
              </>
            )}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setKey(DEFAULT_API_KEY)}>
              Reset to default
            </Button>
            <Button type="submit">Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
