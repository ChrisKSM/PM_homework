import client from './client'

export interface InitiativeAuthCapabilities {
  ad: boolean
  adVia: 'davis-db-api' | 'tvjira-basic'
  token: boolean
  createmeta: boolean
}

export interface InitiativePreflightChecks {
  notOnScreen: string[]
  invalidValues: { field: string; name: string; values: string[]; allowed: string[] }[]
  requiredMissing: { field: string; name: string }[]
}

export interface InitiativePreflightResponse {
  fields: Record<string, unknown>
  ignoredKeys: string[]
  scopeOfChangeField: string | null
  meta: { available: boolean; error: string | null; fieldCount: number }
  checks: InitiativePreflightChecks | null
  auth: InitiativeAuthCapabilities
}

export interface InitiativeCreateRequest {
  fields: Record<string, unknown>
  auth: { mode: 'ad' | 'token'; jiraId?: string; password?: string }
  dropInvalid: boolean
}

export interface InitiativeCreateResponse {
  key: string
  id: string
  url: string
  via: string
  droppedFields: { field: string; reason: string }[]
  ignoredKeys: string[]
  warnings: string[]
  sentFields: string[]
}

export interface InitiativeCreateErrorInfo {
  status?: number
  message: string
  fieldErrors: Record<string, string>
}

export function initiativeCreateError(e: unknown): InitiativeCreateErrorInfo {
  const err = e as { response?: { status?: number; data?: { detail?: unknown } }; message?: string }
  const detail = err?.response?.data?.detail
  const status = err?.response?.status
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const d = detail as { message?: string; fieldErrors?: Record<string, string> }
    return { status, message: d.message || `HTTP ${status}`, fieldErrors: d.fieldErrors ?? {} }
  }
  if (Array.isArray(detail)) {
    return { status, message: detail.map((x) => (x as { msg?: string }).msg ?? '').join('; '), fieldErrors: {} }
  }
  return { status, message: typeof detail === 'string' ? detail : err?.message || '생성 실패', fieldErrors: {} }
}

export const initiativeCreateApi = {
  preflight: (fields: Record<string, unknown>) =>
    client.post<InitiativePreflightResponse>('/initiative/create/preflight', { fields }).then((r) => r.data),
  create: (body: InitiativeCreateRequest) =>
    client.post<InitiativeCreateResponse>('/initiative/create', body).then((r) => r.data),
}
