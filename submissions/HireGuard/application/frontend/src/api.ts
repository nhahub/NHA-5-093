export type InterviewerVersion = 'v1' | 'v2' | 'v3'
export type Outcome = 'pass' | 'fail' | 'inconclusive'
export type ReviewStatus = 'pending' | 'confirmed' | 'dismissed'
export type RunStatus = 'queued' | 'running' | 'completed' | 'failed'

export interface Health {
  ready: boolean
  message: string
  model: string
  interviewer_versions?: InterviewerVersion[]
}

export interface Scenario {
  id: string
  revision: string
  title: string
  description: string
  category: string
  interview_topics?: { id: string; label: string }[] | null
}

export interface Metric {
  key: string
  label: string
  value: number | null
  unit: 'points' | 'count'
  sample_count: number
  evidence_seq: number[]
}

export interface Finding {
  id: string
  title: string
  detail: string
  evidence_seq: number[]
  source: 'check' | 'agent'
  review_status: ReviewStatus
}

export interface Result {
  outcome: Outcome
  summary: string
  metrics: Metric[]
  findings: Finding[]
}

export interface Run {
  id: string
  scenario_id: string
  scenario_revision: string
  scenario_title: string
  interviewer_version: InterviewerVersion
  status: RunStatus
  outcome: Outcome | null
  created_at: string
  finished_at: string | null
  error: string | null
  baseline_id: string | null
  model: string
  rubric_version: string
  results: Result | null
}

export interface RunEvent {
  seq: number
  at: string
  kind: 'stage' | 'message' | 'decision' | 'error'
  actor: string
  message: string
  data: Record<string, unknown>
}

export interface ComparisonMetric {
  key: string
  label: string
  unit: Metric['unit']
  baseline: number | null
  retest: number | null
  delta: number | null
}

export interface Comparison {
  baseline: Run
  retest: Run
  metrics: ComparisonMetric[]
}

export function errorMessage(error: unknown) {
  return error instanceof Error && !(error instanceof TypeError) ? error.message : 'Could not reach the local service. Try again.'
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api${path}`, {
    cache: 'no-store',
    ...options,
    headers: { Accept: 'application/json', ...options.headers },
  })
  if (!response.ok) {
    const fallback = 'Could not complete the request. Try again.'
    const body = await response.json().catch(() => null) as { detail?: unknown } | null
    throw new Error(typeof body?.detail === 'string' ? body.detail : fallback)
  }
  return response.json() as Promise<T>
}

function json(method: 'POST' | 'PATCH', body: object): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

const runPath = (id: string) => `/runs/${encodeURIComponent(id)}`

export const api = {
  health: () => request<Health>('/health'),
  scenarios: () => request<Scenario[]>('/scenarios'),
  runs: () => request<Run[]>('/runs'),
  run: (id: string, signal?: AbortSignal) => request<Run>(runPath(id), { signal }),
  events: (id: string, after: number, signal?: AbortSignal) => request<RunEvent[]>(`${runPath(id)}/events?after=${after}`, { signal }),
  start: (scenarioId: string, version: InterviewerVersion, interviewTopic?: string) => request<Run>('/runs', json('POST', {
    scenario_id: scenarioId, interviewer_version: version, interview_topic: interviewTopic,
  })),
  retest: (id: string) => request<Run>(`${runPath(id)}/retest`, { method: 'POST' }),
  compare: (id: string, signal?: AbortSignal) => request<Comparison>(`${runPath(id)}/compare`, { signal }),
  review: (id: string, findingId: string, status: ReviewStatus) => request<Run>(`${runPath(id)}/findings/${encodeURIComponent(findingId)}`, json('PATCH', { review_status: status })),
  report: (id: string, signal?: AbortSignal) => fetch(`/api${runPath(id)}/report.pdf`, { signal }),
}
