import { useState } from 'react'
import { Calculator, Eye, EyeOff, Loader2, Quote, UserCheck } from 'lucide-react'
import { useAuth } from '@/components/auth-context'
import { Logo } from '@/components/logo'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

const POINTS = [
  { icon: Quote, title: 'Every figure has a source', text: 'Terms link to the document, the page and the exact sentence they came from.' },
  { icon: Calculator, title: 'Calculated, not generated', text: 'Rents, deadlines and overpayments are computed in code. The model never does the maths.' },
  { icon: UserCheck, title: 'Unsure means a human decides', text: 'When the evidence is weak or sources disagree, the analysis pauses for your review.' },
]

export default function LoginPage() {
  const { signIn } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()

  return (
    <div className="grid min-h-dvh bg-white lg:grid-cols-[1.1fr_1fr]">
      <section className="hidden flex-col justify-between bg-navy-900 p-12 text-slate-300 lg:flex xl:p-16">
        <Logo />
        <div className="max-w-lg">
          <p className="text-4xl font-semibold leading-tight tracking-tight text-white">Know what your lease says, and what you should be paying.</p>
          <ul className="mt-10 space-y-6">
            {POINTS.map((p) => (
              <li key={p.title} className="flex gap-4">
                <p.icon className="mt-0.5 size-5 shrink-0 text-emerald-400" />
                <div>
                  <p className="font-medium text-white">{p.title}</p>
                  <p className="mt-1 text-sm leading-relaxed text-slate-400">{p.text}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>
        <p className="text-sm text-slate-400">Commercial lease analysis for tenants in Germany. Not legal advice.</p>
      </section>

      <main className="flex flex-col justify-center px-6 py-12 sm:px-12">
        <div className="mx-auto w-full max-w-sm">
          <Logo dark className="mb-10 lg:hidden" />
          <h1 className="text-2xl font-semibold tracking-tight text-navy-900">Sign in</h1>
          <p className="mt-2 text-sm text-slate-500">Use the account you were given to open your contracts.</p>
          <form
            className="mt-8 space-y-5"
            onSubmit={async (e) => {
              e.preventDefault()
              setBusy(true)
              setError(undefined)
              try {
                await signIn(email, password)
              } catch (err) {
                setError(err instanceof Error ? err.message : String(err))
                setBusy(false)
              }
            }}
          >
            <div className="space-y-1.5">
              <label htmlFor="email" className="text-sm font-medium text-navy-900">Email</label>
              <Input id="email" type="email" autoComplete="username" autoFocus required value={email} onChange={(e) => setEmail(e.target.value)} className="h-11 text-base" />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="password" className="text-sm font-medium text-navy-900">Password</label>
              <div className="relative">
                <Input id="password" type={show ? 'text' : 'password'} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className="h-11 pr-11 text-base" />
                <button type="button" onClick={() => setShow(!show)} aria-label={show ? 'Hide password' : 'Show password'} className="absolute inset-y-0 right-0 flex w-11 cursor-pointer items-center justify-center rounded-lg text-slate-500 outline-none hover:text-slate-800 focus-visible:ring-2 focus-visible:ring-emerald-500/40">
                  {show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              </div>
            </div>
            {error && (
              <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
                {error}
              </p>
            )}
            <Button type="submit" size="lg" className="h-11 w-full" disabled={busy}>
              {busy && <Loader2 className="animate-spin" />}
              {busy ? 'Signing in…' : 'Sign in'}
            </Button>
          </form>
        </div>
      </main>
    </div>
  )
}
