import { fetchWithAuth } from './api'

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
  audit: async (caseId: string): Promise<AuditEntry[]> => {
    return fetchWithAuth(`/api/cases/${caseId}/audit`, { method: 'GET' })
  }
}
