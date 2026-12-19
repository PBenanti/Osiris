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
  audit: async (caseId: string): Promise<AuditEntry[]> => {
    return fetchWithAuth(`/api/cases/${caseId}/audit`, { method: 'GET' })
  }
}
