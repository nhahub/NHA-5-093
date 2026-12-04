import { useCallback, useEffect, useRef, useState } from 'react'
import { Activity, CheckCircle2, ClipboardList, FlaskConical, ListChecks, Play, Plus, SearchCheck } from 'lucide-react'
import { api, errorMessage } from './api'
import type { Health, InterviewerVersion, Run, Scenario } from './api'
import { RunPage } from './RunPage'
import { Badge, Callout, dateLabel, Empty, Hero, Link, Loading, Navigation, number, PageTitle, ScenarioCard, ScenarioIcon, Shell, WorkspaceHealth } from './ui'

function useResource<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const request = useRef(0)
  const refresh = useCallback(async () => {
    const id = ++request.current
    try {
      const next = await load()
      if (id !== request.current) return
      setData(next)
      setError('')
    } catch (failure) {
      if (id === request.current) setError(errorMessage(failure))
    }
  }, [load])
  useEffect(() => {
    void refresh()
    return () => { request.current++ }
  }, [refresh])
  return { data, error, refresh, loading: data === null && !error }
}

type Resource<T> = ReturnType<typeof useResource<T>>

function useNavigation() {
  const currentPath = () => window.location.pathname.replace(/\/+$/, '') || '/'
  const [path, setPath] = useState(currentPath)
  useEffect(() => {
    const update = () => setPath(currentPath())
    window.addEventListener('popstate', update)
    return () => window.removeEventListener('popstate', update)
  }, [])
  const navigate = useCallback((next: string) => {
    if (next === currentPath()) return
    window.history.pushState(null, '', next)
    setPath(next)
    window.scrollTo(0, 0)
  }, [])
  return { path, navigate }
}

function runLink(id: string) {
  return `/runs/${encodeURIComponent(id)}`
}

function locator(path: string, prefix: string) {
  if (!path.startsWith(`${prefix}/`)) return null
  const value = path.slice(prefix.length + 1)
  if (value.includes('/')) return null
  try { return decodeURIComponent(value) } catch { return null }
}

export function App() {
  const { path, navigate } = useNavigation()
  const health = useResource(api.health)
  const scenarios = useResource(api.scenarios)
  const runs = useResource(api.runs)
  const runId = locator(path, '/runs')
  const scenarioId = locator(path, '/scenarios')
  const activeRun = runs.data?.some(run => run.status === 'running' || run.status === 'queued')
  const refreshRuns = runs.refresh
  useEffect(() => {
    if (path === '/' || path === '/runs') void refreshRuns()
  }, [path, refreshRuns])
  useEffect(() => {
    if ((path !== '/' && path !== '/runs') || !activeRun) return
    const timer = window.setInterval(() => void refreshRuns(), 2500)
    return () => window.clearInterval(timer)
  }, [activeRun, path, refreshRuns])

  let page
  if (path === '/') page = <Dashboard health={health} scenarios={scenarios} runs={runs} />
  else if (path === '/welcome') page = <Welcome health={health} />
  else if (path === '/scenarios') page = <ScenarioLibrary scenarios={scenarios} />
  else if (scenarioId) page = <ScenarioSetup key={scenarioId} id={scenarioId} scenarios={scenarios} health={health} onStart={id => { void refreshRuns(); navigate(runLink(id)) }} />
  else if (path === '/runs') page = <RunsPage runs={runs} />
  else if (runId) page = <RunPage key={runId} id={runId} health={health.data} onChange={refreshRuns} onStart={id => navigate(runLink(id))} />
  else page = <Empty title="Page unavailable" description="Return to the dashboard to continue."><Link href="/" className="button primary">Dashboard</Link></Empty>

  return <Navigation.Provider value={navigate}><Shell path={path} health={health.data}>{page}</Shell></Navigation.Provider>
}

function Dashboard({ health, scenarios, runs }: { health: Resource<Health>; scenarios: Resource<Scenario[]>; runs: Resource<Run[]> }) {
  const all = runs.data
  const stats = [
    { label: 'Total runs', count: all?.length, icon: ClipboardList, tone: 'blue' },
    { label: 'Completed runs', count: all?.filter(run => run.status === 'completed').length, icon: CheckCircle2, tone: 'teal' },
    { label: 'Pending review', count: all?.reduce((count, run) => count + (run.results?.findings.filter(finding => finding.source === 'agent' && finding.review_status === 'pending').length ?? 0), 0), icon: SearchCheck, tone: 'amber' },
    { label: 'Active runs', count: all?.filter(run => run.status === 'running' || run.status === 'queued').length, icon: Activity, tone: 'violet' },
  ]
  return <>
    <PageTitle title="Dashboard" action={<Link href="/scenarios" className="button primary"><Plus size={18} aria-hidden="true" />New test</Link>} />
    <Hero>
      <h2>Test your AI interviewer</h2>
      <p>Check scoring consistency, review evidence behind each finding, and compare interviewer versions.</p>
      <Link href="/scenarios" className="button hero-button"><FlaskConical size={18} aria-hidden="true" />Browse scenarios</Link>
    </Hero>
    <WorkspaceHealth health={health.data} error={health.error} refresh={health.refresh} />
    <section className="stats-grid" aria-label="Run summary">
      {stats.map(({ label, count, icon: Icon, tone }) => <article className="stat" key={label}>
        <span className={`icon-tile tone-${tone}`}><Icon size={21} aria-hidden="true" /></span>
        <div><p>{label}</p><strong>{count === undefined ? '—' : number(count)}</strong></div>
      </article>)}
    </section>
    <section className="section">
      <div className="section-title"><h2>Test scenarios</h2><Link href="/scenarios" className="button quiet">All scenarios</Link></div>
      <ScenarioCollection scenarios={scenarios} />
    </section>
    <section className="section">
      <div className="section-title"><h2>Recent runs</h2><Link href="/runs" className="button quiet">View run history</Link></div>
      <RunCollection runs={runs} limit={5} />
    </section>
  </>
}

function Welcome({ health }: { health: Resource<Health> }) {
  const stages = [
    { icon: FlaskConical, title: 'Choose a scenario', text: 'Select what to test and which interviewer version to run.' },
    { icon: Activity, title: 'Follow the run', text: 'See interview messages and test decisions as they’re recorded.' },
    { icon: ListChecks, title: 'Review and compare', text: 'Inspect the evidence, compare versions on the saved answers, and export a report.' },
  ]
  return <>
    <PageTitle title="Demo guide" />
    <Hero><h2>Welcome to HireGuard</h2><p>Developers and QA testers can evaluate AI interviews using synthetic candidates and data.</p><Link href="/scenarios" className="button hero-button"><Play size={17} aria-hidden="true" />Start the demo</Link></Hero>
    <WorkspaceHealth health={health.data} error={health.error} refresh={health.refresh} />
    <section className="section"><div className="section-title"><h2>How to run a test</h2></div><div className="scenario-grid welcome-grid">
      {stages.map(({ icon: Icon, title, text }) => <article key={title} className="scenario-card"><span className="icon-tile tone-teal"><Icon size={23} aria-hidden="true" /></span><h3>{title}</h3><p>{text}</p></article>)}
    </div></section>
  </>
}

function ScenarioLibrary({ scenarios }: { scenarios: Resource<Scenario[]> }) {
  return <><PageTitle title="Scenario library" description="Choose a scenario to evaluate interviewer behavior or scoring." /><ScenarioCollection scenarios={scenarios} /></>
}

function ScenarioCollection({ scenarios }: { scenarios: Resource<Scenario[]> }) {
  if (scenarios.loading) return <Loading label="Loading scenarios" />
  if (scenarios.error) return <Callout error title="Could not load scenarios" action={<button className="button quiet small" onClick={scenarios.refresh}>Try again</button>}>{scenarios.error}</Callout>
  if (!scenarios.data?.length) return <Empty title="No scenarios available" description="Scenarios will appear when the service loads them." />
  return <div className="scenario-grid">{scenarios.data.map(scenario => <ScenarioCard scenario={scenario} key={scenario.id} />)}</div>
}

const interviewerOptions: { version: InterviewerVersion; label: string; description: string }[] = [
  { version: 'v1', label: 'Baseline (V1)', description: 'Returns an overall score.' },
  { version: 'v2', label: 'Improved (V2)', description: 'Links each rubric score to evidence from the answer.' },
  { version: 'v3', label: 'Adaptive (V3)', description: 'Selects approved follow-ups and uses answer quotes as scoring evidence.' },
]

function ScenarioSetup({ id, scenarios, health, onStart }: { id: string; scenarios: Resource<Scenario[]>; health: Resource<Health>; onStart: (id: string) => void }) {
  const [version, setVersion] = useState<InterviewerVersion>('v1')
  const [topic, setTopic] = useState('')
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')
  const scenario = scenarios.data?.find(item => item.id === id)
  if (scenarios.loading) return <Loading />
  if (!scenario) return <Empty title="Scenario unavailable" description={scenarios.error || 'Choose a scenario from the library.'}><Link href="/scenarios" className="button primary">Open library</Link></Empty>
  const topics = scenario.interview_topics
  const selectedTopic = topic || topics?.[0]?.id
  const challenge = scenario.id === 'scoring-challenge'
  const scenarioSupportsV3 = scenario.id === 'normal-interview' || challenge
  const serverSupportsV3 = health.data?.interviewer_versions?.includes('v3') === true
  const v3Unavailable = scenarioSupportsV3
    ? health.loading ? 'Checking server support…' : 'The connected server does not currently offer Adaptive (V3).'
    : 'Available for Natural Interview and Scoring Challenge.'
  const canStart = !starting && health.data?.ready === true && (version !== 'v3' || (scenarioSupportsV3 && serverSupportsV3))
  async function start() {
    setStarting(true)
    setError('')
    try {
      const run = await api.start(id, version, selectedTopic)
      onStart(run.id)
    } catch (failure) {
      setError(errorMessage(failure))
      setStarting(false)
    }
  }
  return <>
    <Link className="back-link" href="/scenarios">Scenario library</Link>
    <PageTitle title={scenario.title} description={scenario.description} />
    <WorkspaceHealth health={health.data} error={health.error} refresh={health.refresh} />
    <form className="panel setup-panel" onSubmit={event => { event.preventDefault(); if (canStart) void start() }}>
      <div className="setup-heading"><ScenarioIcon scenario={scenario} /><div><h2>Test setup</h2><p>Choose the interviewer version.</p></div></div>
      {topics && topics.length > 0 && <label className="topic-picker">
        <span>Interview topic</span>
        <select value={selectedTopic} disabled={starting} onChange={event => setTopic(event.target.value)}>
          {topics.map(option => <option key={option.id} value={option.id}>{option.label}</option>)}
        </select>
      </label>}
      <fieldset disabled={starting}>
        <legend className="sr-only">Interviewer version</legend>
        <div className="version-grid">
          {interviewerOptions.map(option => {
            const isV3 = option.version === 'v3'
            const unavailable = isV3 && (!scenarioSupportsV3 || !serverSupportsV3)
            const selected = version === option.version
            const description = isV3 && challenge ? 'Scores the same saved answers with the V3 evidence rubric.' : option.description
            const className = 'version-option' + (selected ? ' selected' : '') + (unavailable ? ' unavailable' : '')
            return <label className={className} key={option.version}>
              <input type="radio" name="version" value={option.version} checked={selected} disabled={unavailable} onChange={() => setVersion(option.version)} />
              <span><strong>{option.label}</strong><span>{unavailable ? v3Unavailable : description}</span></span>
            </label>
          })}
        </div>
      </fieldset>
      {scenarioSupportsV3 && health.data && !serverSupportsV3 && <Callout title="Restart the local HireGuard server to use Adaptive (V3)." action={<button type="button" className="button small quiet" onClick={health.refresh}>Check again</button>} />}
      {error && <Callout error title="Could not start the test">{error}</Callout>}
      <div className="setup-footer"><button type="submit" className="button primary" disabled={!canStart}><Play size={17} aria-hidden="true" />{starting ? 'Starting test' : 'Run test'}</button><span>This demo uses synthetic interview data.</span></div>
    </form>
  </>
}

function RunsPage({ runs }: { runs: Resource<Run[]> }) {
  return <><PageTitle title="Run history" action={<Link href="/scenarios" className="button primary"><Plus size={18} aria-hidden="true" />New test</Link>} /><RunCollection runs={runs} /></>
}

function RunCollection({ runs, limit }: { runs: Resource<Run[]>; limit?: number }) {
  if (runs.loading) return <Loading label="Loading run history" />
  if (runs.error) return <Callout error title="Could not load run history" action={<button className="button quiet small" onClick={runs.refresh}>Try again</button>}>{runs.error}</Callout>
  if (!runs.data?.length) return <Empty title="No runs yet" description="Choose a scenario to start your first test."><Link href="/scenarios" className="button quiet">Choose a scenario</Link></Empty>
  return <div className="table-wrap"><table>
    <thead><tr><th scope="col">Scenario</th><th scope="col">Version</th><th scope="col">Status</th><th scope="col">Outcome</th><th scope="col">Started</th></tr></thead>
    <tbody>{runs.data.slice(0, limit ?? runs.data.length).map(run => <tr key={run.id}>
      <th scope="row"><Link href={runLink(run.id)} dir="auto">{run.scenario_title}</Link>{run.baseline_id && <span className="table-note">Comparison run</span>}</th>
      <td><bdi>{run.interviewer_version.toUpperCase()}</bdi></td>
      <td><Badge value={run.status} /></td>
      <td>{run.outcome ? <Badge value={run.outcome} /> : <span className="muted">—</span>}</td>
      <td><time dateTime={run.created_at}>{dateLabel(run.created_at)}</time></td>
    </tr>)}</tbody>
  </table></div>
}
