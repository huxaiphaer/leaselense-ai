import { useEffect, useState } from 'react'
import { Bot, LogOut, UserRound } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { api } from '@/lib/api'
import { useAuth } from './auth-context'

type Health = Awaited<ReturnType<typeof api.health>>

export function AccountDialog() {
  const { user, signOut } = useAuth()
  const [open, setOpen] = useState(false)
  const [health, setHealth] = useState<Health>()
  const [error, setError] = useState<string>()

  useEffect(() => {
    if (!open) return
    let alive = true
    api.health().then((h) => alive && setHealth(h))
    return () => {
      alive = false
    }
  }, [open])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="ghost" aria-label="Account" className="px-2.5">
          <UserRound />
          <span className="hidden sm:inline">{user?.name}</span>
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{user?.name}</DialogTitle>
          <DialogDescription>
            {user?.email} · {user?.organisation}
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-sm">
          <Bot className="size-4 text-slate-500" />
          <span className="text-slate-600">Backend:</span>
          {health === undefined ? (
            <span className="text-slate-500">checking…</span>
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
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => signOut().catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)))}
          >
            <LogOut /> Sign out
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
