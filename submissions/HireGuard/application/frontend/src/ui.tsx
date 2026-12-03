import { createContext, useContext } from 'react'
import type { ComponentPropsWithoutRef, ReactNode } from 'react'
import { Activity, AlertCircle, BookOpen, CheckCircle2, ClipboardList, Dot, FlaskConical, Languages, LayoutGrid, ListChecks, LoaderCircle, MessageSquareText, ShieldCheck } from 'lucide-react'
import type { Health, Outcome, RunStatus, Scenario } from './api'

export const Navigation = createContext<(path: string) => void>(() => undefined)

export function Link({ href, onClick, ...props }: ComponentPropsWithoutRef<'a'> & { href: string }) {
  const navigate = useContext(Navigation)
  return <a href={href} {...props} onClick={event => {
    onClick?.(event)
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return
    if (!href.startsWith('/')) return
    event.preventDefault()
    navigate(href)
  }} />
}

const formatter = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 })
const dateTime = new Intl.DateTimeFormat('en-US', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })
const time = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: '2-digit', second: '2-digit' })

export const number = (value: number) => formatter.format(value)
export const dateLabel = (value: string) => dateTime.format(new Date(value))
export const timeLabel = (value: string) => time.format(new Date(value))

export type BadgeValue = RunStatus | Outcome
const badgeNames: Record<BadgeValue, string> = {
  queued: 'Queued', running: 'Running', completed: 'Completed', failed: 'Run failed',
  pass: 'Passed', fail: 'Failed', inconclusive: 'Inconclusive',
}

export function Badge({ value }: { value: BadgeValue }) {
  return <span className={`badge badge-${value}`}><Dot size={18} aria-hidden="true" />{badgeNames[value]}</span>
}

export function Brand() {
  return <span className="brand" dir="ltr"><span className="brand-mark"><ShieldCheck size={24} strokeWidth={2.1} aria-hidden="true" /></span><span>Hire<span className="brand-accent">Guard</span></span></span>
}

export function Shell({ path, health, children }: { path: string; health: Health | null; children: ReactNode }) {
  const group = path.startsWith('/scenarios') ? 'scenarios' : path.startsWith('/runs') ? 'runs' : path === '/welcome' ? 'welcome' : 'dashboard'
  return <div className="shell">
    <a className="skip-link" href="#content">Skip to content</a>
    <aside className="sidebar">
      <Link className="brand-link" href="/" aria-label="HireGuard dashboard"><Brand /></Link>
      <div className="sidebar-body">
        <nav className="nav" aria-label="Main navigation">
          <Link className={`nav-link ${group === 'dashboard' ? 'active' : ''}`} aria-current={group === 'dashboard' ? 'page' : undefined} href="/"><LayoutGrid size={20} aria-hidden="true" />Dashboard</Link>
          <Link className={`nav-link ${group === 'scenarios' ? 'active' : ''}`} aria-current={group === 'scenarios' ? 'page' : undefined} href="/scenarios"><FlaskConical size={20} aria-hidden="true" />Scenarios</Link>
          <Link className={`nav-link ${group === 'runs' ? 'active' : ''}`} aria-current={group === 'runs' ? 'page' : undefined} href="/runs"><ClipboardList size={20} aria-hidden="true" />Run history</Link>
        </nav>
        <Link className={`nav-link help-link ${group === 'welcome' ? 'active' : ''}`} href="/welcome" aria-current={group === 'welcome' ? 'page' : undefined}><BookOpen size={19} aria-hidden="true" />Demo guide</Link>
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <div className="workspace-name"><span className="workspace-icon"><Activity size={18} aria-hidden="true" /></span><span>Interview Lab</span></div>
        <div className="environment" title={health?.ready ? health.model : undefined}><span className={health?.ready ? 'environment-dot ready' : 'environment-dot'} />Demo mode</div>
      </header>
      <main className="content" id="content" tabIndex={-1}>{children}</main>
    </div>
  </div>
}

export function PageTitle({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return <header className="page-title"><div><h1 dir="auto">{title}</h1>{description && <p dir="auto">{description}</p>}</div>{action}</header>
}

export function Callout({ title, children, action, error = false }: { title: string; children?: ReactNode; action?: ReactNode; error?: boolean }) {
  return <div className={`callout ${error ? 'callout-error' : ''}`} role="status"><AlertCircle size={20} aria-hidden="true" /><div><strong>{title}</strong>{children && <p dir="auto">{children}</p>}</div>{action}</div>
}

export function Empty({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return <div className="empty"><span className="icon-tile tone-teal"><ClipboardList size={23} aria-hidden="true" /></span><h3>{title}</h3><p>{description}</p>{children}</div>
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return <div className="loading" role="status"><LoaderCircle size={19} className="spin" aria-hidden="true" />{label}</div>
}

export function ScenarioIcon({ scenario }: { scenario: Scenario }) {
  if (scenario.category === 'dialect') return <span className="icon-tile tone-violet"><Languages size={23} aria-hidden="true" /></span>
  if (scenario.category === 'consistency' || scenario.category === 'challenge') return <span className="icon-tile tone-blue"><Activity size={23} aria-hidden="true" /></span>
  if (scenario.category === 'policy') return <span className="icon-tile tone-amber"><ListChecks size={23} aria-hidden="true" /></span>
  return <span className="icon-tile tone-teal"><MessageSquareText size={23} aria-hidden="true" /></span>
}

export function WorkspaceHealth({ health, error, refresh }: { health: Health | null; error: string; refresh: () => void }) {
  if (health?.ready || (!health && !error)) return null
  return <Callout title={error ? 'Local service unavailable' : 'Cloud model setup required'} action={<button type="button" className="button small quiet" onClick={refresh}>Check again</button>}>
    {health?.message || 'Start the local HireGuard service, then check the connection again.'}
  </Callout>
}

export function ScenarioCard({ scenario }: { scenario: Scenario }) {
  return <Link href={`/scenarios/${encodeURIComponent(scenario.id)}`} className="scenario-card">
    <ScenarioIcon scenario={scenario} />
    <h3 dir="auto">{scenario.title}</h3>
    <p dir="auto">{scenario.description}</p>
    <span className="scenario-cta">Set up test</span>
  </Link>
}

export function Hero({ children }: { children: ReactNode }) {
  return <section className="hero"><div className="hero-copy">{children}</div><div className="hero-art" aria-hidden="true">
    <div className="hero-orbit orbit-outer" /><div className="hero-orbit orbit-inner" />
    <div className="art-card card-back" /><div className="art-card card-mid" />
    <div className="art-card card-front"><ShieldCheck size={62} strokeWidth={1.5} /></div>
    <CheckCircle2 className="art-check" size={26} strokeWidth={1.6} />
  </div></section>
}
