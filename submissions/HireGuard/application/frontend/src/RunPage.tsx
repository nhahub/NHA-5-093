import { useEffect, useState } from 'react'
import { Activity, AlertCircle, CheckCircle2, ClipboardList, Download, GitCompareArrows, MessageSquareText, RotateCw, Workflow, Wrench } from 'lucide-react'
import { api, errorMessage } from './api'
import type { Comparison, Finding, Health, InterviewerVersion, Metric, ReviewStatus, Run, RunEvent } from './api'
import { Badge, Callout, dateLabel, Link, Loading, number, PageTitle, timeLabel } from './ui'

const terminal = (run: Run | null) => run?.status === 'completed' || run?.status === 'failed'
const signedNumber = new Intl.NumberFormat('en-US', { maximumFractionDigits: 2, signDisplay: 'exceptZero' })
const scoringMethods: Record<InterviewerVersion, string> = {
  v1: 'Overall score (0–100)',
  v2: 'Four criteria (0–25 each)',
  v3: 'Weighted rubric with verified quotes',
}

function useRun(id: string) {
  const [run, setRun] = useState<Run | null>(null)
  const [events, setEvents] = useState<RunEvent[]>([])
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let cursor = 0
    let timer: number | undefined
    let loaded = false
    async function poll() {
      try {
        const current = await api.run(id, controller.signal)
        loaded = true
        // Read events after the run so a terminal status includes its final stored event.
        const batch = await api.events(id, cursor, controller.signal)
        if (controller.signal.aborted) return
        setRun(current)
        if (batch.length) {
          cursor = batch[batch.length - 1]!.seq
          setEvents(existing => [...existing, ...batch.filter(event => event.seq > (existing.at(-1)?.seq ?? 0))])
        }
        setError('')
        if (terminal(current)) return
      } catch (failure) {
        if (controller.signal.aborted) return
        setError(errorMessage(failure))
        if (!loaded) return
      }
      timer = window.setTimeout(() => void poll(), 1000)
    }
    void poll()
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [id, retry])

  return { run, events, error, setRun, refresh: () => setRetry(value => value + 1) }
}

const actorLabels: Record<string, string> = {
  question_planner: 'Question Planner', answer_assessor: 'Answer Assessor', score_verifier: 'Score Verifier',
  candidate: 'Synthetic candidate', interviewer: 'Demo interviewer', scenario: 'Scenario',
  evaluator: 'Evaluation agent', evaluation: 'Evaluation agent', reporter: 'Reporting agent',
  reporting: 'Reporting agent', flow: 'Test engine', worker: 'Run service', system: 'Run service',
  adaptive: 'Follow-up selection', checks: 'Automated checks',
}

const eventIcons = { stage: Activity, decision: Workflow, message: MessageSquareText, error: AlertCircle }

export function RunPage({ id, health, onChange, onStart }: { id: string; health: Health | null; onChange: () => void; onStart: (id: string) => void }) {
  const { run, events, error, setRun, refresh } = useRun(id)
  const [actionError, setActionError] = useState('')
  const [starting, setStarting] = useState<'rerun' | 'compare' | null>(null)
  const [downloading, setDownloading] = useState(false)
  const [reviewing, setReviewing] = useState(false)
  const [selectedEvidence, setSelectedEvidence] = useState<number | null>(null)
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [comparisonError, setComparisonError] = useState('')
  const [baselineEvents, setBaselineEvents] = useState<RunEvent[] | null>(null)
  const [baselineEventsError, setBaselineEventsError] = useState('')
  const finished = terminal(run)
  const baselineId = run?.baseline_id
  useEffect(() => {
    if (finished) onChange()
  }, [finished, onChange])
  useEffect(() => {
    if (!finished || !baselineId) return
    const controller = new AbortController()
    api.compare(id, controller.signal).then(setComparison).catch(failure => {
      if (!controller.signal.aborted) setComparisonError(errorMessage(failure))
    })
    api.events(baselineId, 0, controller.signal).then(setBaselineEvents).catch(failure => {
      if (!controller.signal.aborted) setBaselineEventsError(errorMessage(failure))
    })
    return () => controller.abort()
  }, [baselineId, finished, id])

  function focusEvidence(seq: number) {
    setSelectedEvidence(seq)
    const event = document.getElementById(`event-${seq}`)
    event?.focus({ preventScroll: true })
    event?.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
  }

  async function startRun(current: Run, action: 'rerun' | 'compare') {
    setActionError('')
    setStarting(action)
    try {
      const next = action === 'rerun'
        ? await api.start(current.scenario_id, current.interviewer_version)
        : await api.retest(current.id)
      onChange()
      onStart(next.id)
    } catch (failure) {
      setActionError(errorMessage(failure))
      setStarting(null)
    }
  }

  async function downloadReport() {
    setActionError('')
    setDownloading(true)
    try {
      const response = await api.report(id)
      if (!response.ok) {
        const body = await response.json().catch(() => null) as { detail?: unknown } | null
        throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not generate the report.')
      }
      const pdf = await response.blob()
      if (pdf.type !== 'application/pdf') throw new Error('The service returned an invalid PDF.')
      const url = URL.createObjectURL(pdf)
      const link = document.createElement('a')
      link.href = url
      link.download = `HireGuard-${baselineId ? 'comparison' : 'report'}-${id.slice(0, 8)}.pdf`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (failure) {
      setActionError(errorMessage(failure))
    } finally {
      setDownloading(false)
    }
  }

  async function review(finding: Finding, status: ReviewStatus) {
    setActionError('')
    setReviewing(true)
    try {
      const updated = await api.review(id, finding.id, status)
      setRun(updated)
      onChange()
    } catch (failure) {
      setActionError(errorMessage(failure))
    } finally {
      setReviewing(false)
    }
  }

  if (!run) return <>
    <Link className="back-link" href="/runs">Run history</Link>
    {error ? <Callout error title="Could not open run" action={<button type="button" className="button small quiet" onClick={refresh}>Try again</button>}>{error}</Callout> : <Loading label="Loading run" />}
  </>

  const canCompare = run.status === 'completed' && run.interviewer_version === 'v1'
  const startDisabled = starting !== null || health?.ready !== true
  const versionLabel = run.interviewer_version.toUpperCase()
  const baselineVersion = comparison?.baseline.interviewer_version.toUpperCase()
  return <>
    <Link className="back-link" href="/runs">Run history</Link>
    <PageTitle title={run.scenario_title} description={canCompare ? 'Run again starts a fresh test. The comparison reuses this run’s saved questions and answers.' : undefined} action={finished && <div className="actions">
      <button type="button" className="button primary" disabled={startDisabled} onClick={() => void startRun(run, 'rerun')}><RotateCw size={17} aria-hidden="true" />{starting === 'rerun' ? `Starting ${versionLabel} run` : `Run again (${versionLabel})`}</button>
      {canCompare && <button type="button" className="button secondary" disabled={startDisabled} onClick={() => void startRun(run, 'compare')}><GitCompareArrows size={17} aria-hidden="true" />{starting === 'compare' ? 'Starting comparison' : 'Compare V1 with V2'}</button>}
      <button type="button" className="button secondary" disabled={downloading} onClick={downloadReport}><Download size={17} aria-hidden="true" />{downloading ? 'Preparing report' : baselineId ? 'Download comparison PDF' : 'Download report PDF'}</button>
    </div>} />
    <div className="run-meta"><Badge value={run.status} />{run.outcome && <Badge value={run.outcome} />}<span className="plain-badge">Interviewer {versionLabel}</span><time dateTime={run.created_at}>{dateLabel(run.created_at)}</time>{baselineId && <Link href={`/runs/${encodeURIComponent(baselineId)}`}>Original run{baselineVersion && ` (${baselineVersion})`}</Link>}</div>
    {actionError && <Callout error title="Could not complete the action">{actionError}</Callout>}
    {error && <Callout error title="Could not update the run log" action={<button type="button" className="button small quiet" onClick={refresh}>Try again</button>}>{error}</Callout>}
    {run.error && <Callout error title="Run stopped">{run.error}</Callout>}
    {finished && health?.ready === false && <Callout title="Cloud model setup required">{health.message}</Callout>}

    {baselineId && finished && <section className="section comparison-section">
      <div className="section-title"><div><h2><GitCompareArrows size={22} aria-hidden="true" />Compare versions</h2><p>The original run and retest used the same saved inputs.</p></div></div>
      {comparisonError ? <Callout error title="Could not load comparison">{comparisonError}</Callout> : comparison ? <ComparisonView comparison={comparison} /> : <Loading label="Loading comparison" />}
      {baselineEventsError ? <Callout error title="Could not load original responses">{baselineEventsError}</Callout> : baselineEvents && <ComparedResponses baseline={baselineEvents} retest={events} baselineVersion={baselineVersion} comparisonVersion={versionLabel} />}
    </section>}

    {run.results?.summary && <section className="result-summary panel"><span className="icon-tile tone-teal"><ClipboardList size={22} aria-hidden="true" /></span><div><h2>Result summary</h2><p dir="auto">{run.results.summary}</p></div></section>}

    <div className="run-grid">
      <section className="panel timeline-panel" aria-labelledby="events-heading">
        <div className="panel-title"><h2 id="events-heading">Interview log</h2><span className="plain-badge">{number(events.length)} {events.length === 1 ? 'event' : 'events'}</span></div>
        {events.length ? <ol className="event-list">{events.map(event => <EventItem key={event.seq} event={event} selected={selectedEvidence === event.seq} onEvidence={focusEvidence} />)}</ol> : finished ? <p className="panel-message">No events were recorded for this run.</p> : <Loading label={run.status === 'queued' ? 'Waiting to start' : 'Waiting for the first event'} />}
      </section>

      <div className="results-stack">
        <section className="panel result-panel">
          <div className="panel-title"><h2>Metrics</h2></div>
          {run.results?.metrics.length ? <div className="detail-list">{run.results.metrics.map(metric => <MetricItem key={metric.key} metric={metric} onEvidence={focusEvidence} />)}</div> : <p className="panel-message">{finished ? 'No completed measurements.' : 'Metrics appear when the test finishes.'}</p>}
        </section>
        <section className="panel result-panel">
          <div className="panel-title"><h2>Findings</h2></div>
          {run.results?.findings.length ? <div className="detail-list">{run.results.findings.map(finding => <FindingItem key={finding.id} finding={finding} reviewing={reviewing} onReview={status => void review(finding, status)} onEvidence={focusEvidence} />)}</div> : <p className="panel-message">{run.status === 'failed' ? 'No findings were recorded before the run stopped.' : finished ? 'No findings were recorded.' : 'Findings appear when evaluation finishes.'}</p>}
        </section>
        <section className="panel result-panel" aria-labelledby="run-settings-heading">
          <div className="panel-title"><h2 id="run-settings-heading">Run settings</h2></div>
          <dl className="metadata">
            <div><dt>Interviewer version</dt><dd><strong>{versionLabel}</strong></dd></div>
            <div><dt>Scoring method</dt><dd>{scoringMethods[run.interviewer_version]}</dd></div>
            <div><dt>AI model</dt><dd><bdi>{run.model}</bdi></dd></div>
          </dl>
        </section>
      </div>
    </div>
  </>
}

type RubricCriterion = {
  id: string; name: string; points: number; max_points: number; justification: string; evidence_seq: number[]
  level?: 'missing' | 'partial' | 'meets' | 'full'; quote?: string
}

const rubricLevels = { missing: 'Missing', partial: 'Partial', meets: 'Meets expectations', full: 'Full credit' }

function isCriterion(value: unknown): value is RubricCriterion {
  if (!value || typeof value !== 'object') return false
  const item = value as Partial<RubricCriterion>
  return typeof item.id === 'string' && typeof item.name === 'string' && typeof item.points === 'number'
    && typeof item.max_points === 'number' && typeof item.justification === 'string'
    && Array.isArray(item.evidence_seq) && item.evidence_seq.every(seq => typeof seq === 'number')
}

function Score({ value }: { value: unknown }) {
  if (typeof value !== 'number') return null
  return <span className="event-score">Score {number(value)} / 100</span>
}

function EventItem({ event, selected, onEvidence }: { event: RunEvent; selected: boolean; onEvidence: (seq: number) => void }) {
  const Icon = eventIcons[event.kind] ?? Activity
  const actor = actorLabels[event.actor.toLowerCase()] ?? event.actor
  const tool = event.kind === 'stage' && typeof event.data.tool === 'string' ? event.data.tool.replace(/_+/g, ' ').trim() : ''
  const rubric = Array.isArray(event.data.rubric) ? event.data.rubric.filter(isCriterion) : []
  const followUpReason = typeof event.data.follow_up_reason === 'string' ? event.data.follow_up_reason : ''
  const parentAnswer = typeof event.data.parent_answer_seq === 'number' ? event.data.parent_answer_seq : null
  const followUpQuestion = event.data.message_role === 'question' && parentAnswer !== null
  return <li id={`event-${event.seq}`} tabIndex={-1} className={`event event-${event.kind} ${selected ? 'event-selected' : ''}`}>
    <span className="event-icon"><Icon size={17} aria-hidden="true" /></span>
    <div className="event-info"><div className="event-heading"><strong dir="auto">{actor}</strong><span>Event {number(event.seq)} · <time dateTime={event.at}>{timeLabel(event.at)}</time></span></div>
      <p dir="auto">{event.message}</p>
      {tool && <span className="plain-badge event-tool"><Wrench size={13} aria-hidden="true" />Tool · {tool.charAt(0).toUpperCase() + tool.slice(1)}</span>}
      {event.data.unscored === true ? <span className="event-score event-unscored">Unscored</span> : <Score value={event.data.score} />}
      {followUpQuestion && <span className="plain-badge event-tool">Follow-up question</span>}
      {followUpReason && followUpReason !== event.message && <p className="follow-up-reason"><strong>Reason</strong> <bdi dir="auto">{followUpReason}</bdi></p>}
      {parentAnswer !== null && <Evidence seqs={[parentAnswer]} onEvidence={onEvidence} label="Parent answer" />}
      {rubric.length > 0 && <details className="event-rubric"><summary>Rubric breakdown</summary><ul>
        {rubric.map(criterion => <li key={criterion.id}><div className="rubric-title"><strong dir="auto">{criterion.name}</strong><bdi>{number(criterion.points)} / {number(criterion.max_points)}</bdi></div>
          {criterion.level && Object.hasOwn(rubricLevels, criterion.level) && <span className="plain-badge">{rubricLevels[criterion.level]}</span>}
          <p dir="auto">{criterion.justification}</p>
          {typeof criterion.quote === 'string' && criterion.quote && <blockquote className="rubric-quote" dir="auto">{criterion.quote}</blockquote>}
          <Evidence seqs={criterion.evidence_seq} onEvidence={onEvidence} /></li>)}
      </ul></details>}
      {Object.keys(event.data).length > 0 && <details><summary>Event data</summary><pre>{JSON.stringify(event.data, null, 2)}</pre></details>}
    </div>
  </li>
}

function Evidence({ seqs, onEvidence, label = 'Evidence' }: { seqs: number[]; onEvidence: (seq: number) => void; label?: string }) {
  if (!seqs.length) return null
  return <div className="evidence-links" aria-label={label}>{seqs.map(seq => <button className="evidence-link" type="button" key={seq} onClick={() => onEvidence(seq)}><MessageSquareText size={14} aria-hidden="true" />{label} {number(seq)}</button>)}</div>
}

function MetricItem({ metric, onEvidence }: { metric: Metric; onEvidence: (seq: number) => void }) {
  return <article className="metric-item">
    <div className="metric-head"><h3 dir="auto">{metric.label}</h3><strong>{metric.value === null ? 'Inconclusive' : <>{number(metric.value)}{metric.unit === 'points' && <small> {metric.value === 1 ? 'point' : 'points'}</small>}</>}</strong></div>
    <p>Sample size {number(metric.sample_count)}</p>
    <Evidence seqs={metric.evidence_seq} onEvidence={onEvidence} />
  </article>
}

const reviewLabels: Record<ReviewStatus, string> = { confirmed: 'Confirmed', dismissed: 'Dismissed', pending: 'Pending review' }

function FindingItem({ finding, reviewing, onReview, onEvidence }: { finding: Finding; reviewing: boolean; onReview: (status: ReviewStatus) => void; onEvidence: (seq: number) => void }) {
  return <article className="finding-item">
    <div className="finding-tags"><span className="plain-badge">{finding.source === 'check' ? 'Automated check' : 'Evaluation agent'}</span>{finding.source === 'agent' && <span className={`review-tag review-${finding.review_status}`}>{reviewLabels[finding.review_status]}</span>}</div>
    <h3 dir="auto">{finding.title}</h3><p dir="auto">{finding.detail}</p>
    <Evidence seqs={finding.evidence_seq} onEvidence={onEvidence} />
    {finding.source === 'agent' && <div className="actions review-actions">
      {finding.review_status !== 'confirmed' && <button type="button" className="button small secondary" disabled={reviewing} onClick={() => onReview('confirmed')}><CheckCircle2 size={15} aria-hidden="true" />Confirm</button>}
      {finding.review_status !== 'dismissed' && <button type="button" className="button small quiet" disabled={reviewing} onClick={() => onReview('dismissed')}>Dismiss</button>}
      {finding.review_status !== 'pending' && <button type="button" className="button small quiet" disabled={reviewing} onClick={() => onReview('pending')}>Reopen review</button>}
    </div>}
  </article>
}

function ComparisonView({ comparison }: { comparison: Comparison }) {
  function value(item: number | null, delta = false) {
    if (item === null) return 'Unavailable'
    return delta ? signedNumber.format(item) : number(item)
  }
  return <div className="comparison-view">
    <div className="compare-cards">{[comparison.baseline, comparison.retest].map((item, index) => <div className="panel compare-card" key={item.id}>
      <div><h3>{index === 0 ? 'Original run' : 'Comparison run'}</h3><span className="plain-badge">{item.interviewer_version.toUpperCase()}</span></div>
      <div className="actions"><Badge value={item.status} />{item.outcome && <Badge value={item.outcome} />}</div>
    </div>)}</div>
    {comparison.metrics.length > 0 && <div className="table-wrap"><table><thead><tr><th scope="col">Metric</th><th scope="col">Original ({comparison.baseline.interviewer_version.toUpperCase()})</th><th scope="col">Comparison ({comparison.retest.interviewer_version.toUpperCase()})</th><th scope="col">Difference</th></tr></thead><tbody>{comparison.metrics.map(metric => <tr key={metric.key}>
      <th scope="row"><bdi>{metric.label}</bdi>{metric.unit === 'points' && <span className="table-note">Points</span>}</th>
      <td><bdi>{value(metric.baseline)}</bdi></td><td><bdi>{value(metric.retest)}</bdi></td><td><bdi>{value(metric.delta, true)}</bdi></td>
    </tr>)}</tbody></table></div>}
  </div>
}

function ComparedResponses({ baseline, retest, baselineVersion, comparisonVersion }: {
  baseline: RunEvent[]; retest: RunEvent[]; baselineVersion: string | undefined; comparisonVersion: string
}) {
  const questions = new Map<string, string>()
  const responses = (events: RunEvent[]) => {
    const result = new Map<string, RunEvent>()
    for (const event of events) {
      const caseId = event.data.case_id
      if (typeof caseId !== 'string') continue
      if (event.data.message_role === 'question') questions.set(caseId, event.message)
      if (event.data.message_role === 'feedback') result.set(caseId, event)
    }
    return result
  }
  const original = responses(baseline)
  const repeated = responses(retest)
  const cases = new Set([...original.keys(), ...repeated.keys()])
  if (!cases.size) return null

  return <details className="panel compared-responses"><summary>Compare interviewer responses</summary>
    {Array.from(cases, caseId => <article key={caseId}>
      {questions.has(caseId) && <h3 dir="auto">{questions.get(caseId)}</h3>}
      <div className="compare-cards">
        {([
          { event: original.get(caseId), name: baselineVersion ? `Original (${baselineVersion})` : 'Original run' },
          { event: repeated.get(caseId), name: `Comparison (${comparisonVersion})` },
        ]).map(({ event, name }) =>
          <div className="compared-response" key={name}><strong>{name}</strong>{event ? <><p dir="auto">{event.message}</p><Score value={event.data.score} /></> : <p>No response recorded.</p>}</div>,
        )}
      </div>
    </article>)}
  </details>
}
