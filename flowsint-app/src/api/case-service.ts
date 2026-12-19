import { fetchWithAuth } from './api'
import { useAuthStore } from '@/stores/auth-store'

const API_URL = import.meta.env.VITE_API_URL ?? ''

export type OsirisCase = {
  id: string
  investigation_id: string | null
  title: string
  purpose: string
  scope: string
  status: 'open' | 'closed' | 'purged'
  opened_at: string
  retain_until: string
  collectable: boolean
  n_assertions: number
  n_entities: number
  n_sources: number
  n_pending: number
}

export type AuditEntry = {
  seq: number
  at: string
  module: string
  action: string
  target: string
}

export type Assertion = {
  id: string
  entity_id: string
  schema_name: string
  prop: string
  value: string
  kind: 'fact' | 'inference' | 'hypothesis'
  confidence: number
  valid_from: string | null
  valid_to: string | null
  collected_at: string
  source_id: string | null
  source_url: string | null
  source_publisher: string | null
  note: string
  review: 'confirmed' | 'rejected' | null
  review_note: string
  graph_changes?: number | null
}

export type IngestResult = {
  filename: string
  sha256: string
  pages: number
  characters: number
  counts: Record<string, number>
  metadata: Record<string, string>
  in_graph: boolean
}

export type TimelineEvent = {
  day: string
  entity_id: string
  schema_name: string
  what: string
  kind: 'fact' | 'inference' | 'hypothesis'
  note: string
  source: string
}

export type CaseSource = {
  id: string
  url: string
  publisher: string
  license: string
  reliability: string
  retrieved_at: string
  sha256: string | null
}

export type SearchResult = {
  assertions: Assertion[]
  passages: { source_id: string; source: string; page: number; snippet: string }[]
}

export type Watch = {
  id: string
  sketch_id: string
  module: string
  target: string
  created_at: string
  last_run_at: string | null
  changed_at: string | null
  last_changes: { entity: string; prop: string; value: string }[]
  last_error: string
}

export type Advice = {
  ready: boolean
  error?: string
  model?: string
  considered?: number
  discarded?: number
  truncated?: boolean
  observations?: {
    kind: 'lacuna' | 'contraddizione' | 'pista'
    text: string
    references: { id: string; text: string }[]
  }[]
}

export type CaseCreate = {
  title: string
  purpose: string
  retain_until: string
  scope?: string
}

export const caseService = {
  getByInvestigation: async (investigationId: string): Promise<OsirisCase | null> => {
    return fetchWithAuth(`/api/cases/by-investigation/${investigationId}`, { method: 'GET' })
  },
  open: async (investigationId: string, body: CaseCreate): Promise<OsirisCase> => {
    return fetchWithAuth(`/api/cases/by-investigation/${investigationId}`, {
      method: 'POST',
      body: JSON.stringify(body)
    })
  },
  close: async (caseId: string): Promise<OsirisCase> => {
    return fetchWithAuth(`/api/cases/${caseId}/close`, { method: 'POST' })
  },
  assertions: async (caseId: string, entityId: string): Promise<Assertion[]> => {
    return fetchWithAuth(
      `/api/cases/${caseId}/assertions?entity_id=${encodeURIComponent(entityId)}`,
      { method: 'GET' }
    )
  },
  uploadDocument: async (caseId: string, file: File, sketchId?: string): Promise<IngestResult> => {
    const body = new FormData()
    body.append('file', file)
    if (sketchId) body.append('sketch_id', sketchId)
    return fetchWithAuth(`/api/cases/${caseId}/documents`, { method: 'POST', body })
  },
  // Il rapporto è un file: si scarica con il token e si consegna al browser.
  downloadReport: async (caseId: string, filename: string): Promise<void> => {
    const token = useAuthStore.getState().token
    const response = await fetch(`${API_URL}/api/cases/${caseId}/report`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {}
    })
    if (!response.ok) throw new Error(`Rapporto non disponibile (${response.status})`)
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.click()
    URL.revokeObjectURL(url)
  },
  hypotheses: async (caseId: string, pendingOnly = false): Promise<Assertion[]> => {
    return fetchWithAuth(`/api/cases/${caseId}/hypotheses?pending_only=${pendingOnly}`, {
      method: 'GET'
    })
  },
  reviewHypothesis: async (
    caseId: string,
    assertionId: string,
    confirmed: boolean,
    note: string
  ): Promise<Assertion> => {
    return fetchWithAuth(`/api/cases/${caseId}/hypotheses/${assertionId}/review`, {
      method: 'POST',
      body: JSON.stringify({ confirmed, note })
    })
  },
  timeline: async (caseId: string): Promise<TimelineEvent[]> => {
    return fetchWithAuth(`/api/cases/${caseId}/timeline`, { method: 'GET' })
  },
  sources: async (caseId: string): Promise<CaseSource[]> => {
    return fetchWithAuth(`/api/cases/${caseId}/sources`, { method: 'GET' })
  },
  rateSource: async (caseId: string, sourceId: string, grade: string): Promise<CaseSource> => {
    return fetchWithAuth(`/api/cases/${caseId}/sources/${sourceId}/reliability`, {
      method: 'POST',
      body: JSON.stringify({ reliability: grade })
    })
  },
  search: async (caseId: string, text: string): Promise<SearchResult> => {
    return fetchWithAuth(`/api/cases/${caseId}/search?q=${encodeURIComponent(text)}`, {
      method: 'GET'
    })
  },
  watches: async (caseId: string): Promise<Watch[]> => {
    return fetchWithAuth(`/api/cases/${caseId}/watches`, { method: 'GET' })
  },
  addWatch: async (
    caseId: string,
    sketchId: string,
    module: string,
    target: string
  ): Promise<Watch> => {
    return fetchWithAuth(`/api/cases/${caseId}/watches`, {
      method: 'POST',
      body: JSON.stringify({ sketch_id: sketchId, module, target })
    })
  },
  removeWatch: async (caseId: string, watchId: string): Promise<null> => {
    return fetchWithAuth(`/api/cases/${caseId}/watches/${watchId}`, { method: 'DELETE' })
  },
  runWatch: async (caseId: string, watchId: string): Promise<{ id: string }> => {
    return fetchWithAuth(`/api/cases/${caseId}/watches/${watchId}/run`, { method: 'POST' })
  },
  askAssistant: async (caseId: string): Promise<{ id: string }> => {
    return fetchWithAuth(`/api/cases/${caseId}/assistant`, { method: 'POST' })
  },
  readAssistant: async (caseId: string, taskId: string): Promise<Advice> => {
    return fetchWithAuth(`/api/cases/${caseId}/assistant/${taskId}`, { method: 'GET' })
  },
  audit: async (caseId: string): Promise<AuditEntry[]> => {
    return fetchWithAuth(`/api/cases/${caseId}/audit`, { method: 'GET' })
  }
}
