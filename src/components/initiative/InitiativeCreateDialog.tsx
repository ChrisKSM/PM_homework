import { useEffect, useMemo, useState } from 'react'
import { clsx } from 'clsx'
import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Copy, ExternalLink, KeyRound, Loader2, ShieldCheck, X } from 'lucide-react'
import {
  initiativeCreateApi,
  initiativeCreateError,
  type InitiativeCreateResponse,
  type InitiativePreflightResponse,
} from '../../api/initiativeCreateApi'
import { FIELD_GUIDES } from '../../data/initiativeTemplate'
import { buildInitiativePayload } from '../../utils/initiativePayload'
import type { InitiativeForm } from '../../utils/initiativeValidation'
import { inputClass } from './InitiativeFieldShell'

interface Props {
  open: boolean
  form: InitiativeForm
  missingCount: number
  errorCount: number
  defaultJiraId: string
  /** 이 초안으로 이미 생성한 key — 중복 생성 경고 */
  previousKey?: string | null
  onClose: () => void
  onCreated?: (result: InitiativeCreateResponse) => void
}

const EXTRA_LABELS: Record<string, string> = {
  customfield_35456: 'PO',
  customfield_35441: 'Start Date',
  labels: 'Labels',
}

const FIELD_LABELS: Record<string, string> = Object.values(FIELD_GUIDES).reduce<Record<string, string>>(
  (acc, g) => (acc[g.jiraField] ? acc : { ...acc, [g.jiraField]: g.label }),
  { ...EXTRA_LABELS }
)

const fieldLabel = (id: string, name?: string) => name || FIELD_LABELS[id] || id

function PreflightPanel({
  data,
  loading,
  error,
  dropInvalid,
}: {
  data?: InitiativePreflightResponse
  loading: boolean
  error: string | null
  dropInvalid: boolean
}) {
  if (loading) {
    return (
      <p className="flex items-center gap-1.5 text-xs text-gray-500">
        <Loader2 size={13} className="animate-spin" /> Jira 생성 화면 기준으로 검증 중…
      </p>
    )
  }
  if (error) return <p className="rounded-md bg-red-50 px-2.5 py-2 text-xs text-red-700">사전 검증 실패 — {error}</p>
  if (!data) return null
  if (!data.meta.available || !data.checks) {
    return (
      <p className="rounded-md bg-amber-50 px-2.5 py-2 text-[11px] leading-relaxed text-amber-800">
        Jira createmeta 조회 불가 ({data.meta.error}). 생성 시 Jira가 거부한 필드를 빼고 다시 시도합니다.
      </p>
    )
  }
  const { notOnScreen, invalidValues, requiredMissing } = data.checks
  const clean = notOnScreen.length === 0 && invalidValues.length === 0 && requiredMissing.length === 0
  return (
    <div className="space-y-1.5 text-[11px]" data-testid="preflight">
      {clean ? (
        <p className="flex items-center gap-1.5 rounded-md bg-emerald-50 px-2.5 py-2 text-emerald-800">
          <ShieldCheck size={13} /> Jira 생성 화면 기준 문제 없음 ({data.meta.fieldCount}개 필드 확인)
        </p>
      ) : null}
      {requiredMissing.length > 0 ? (
        <div className="rounded-md bg-red-50 px-2.5 py-2 text-red-800">
          <p className="font-semibold">Jira 필수 필드 누락 — 생성이 거부됩니다</p>
          <p>{requiredMissing.map((r) => fieldLabel(r.field, r.name)).join(', ')}</p>
        </div>
      ) : null}
      {invalidValues.length > 0 ? (
        <div className="rounded-md bg-amber-50 px-2.5 py-2 text-amber-900">
          <p className="font-semibold">허용값이 아닌 값{dropInvalid ? ' (제외하고 생성)' : ' — 생성이 거부됩니다'}</p>
          <ul className="space-y-0.5">
            {invalidValues.map((v) => (
              <li key={v.field}>
                {fieldLabel(v.field, v.name)}: <b>{v.values.join(', ')}</b>
                <span className="text-amber-700"> (허용: {v.allowed.slice(0, 6).join(', ')}{v.allowed.length > 6 ? ' …' : ''})</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {notOnScreen.length > 0 ? (
        <p className="rounded-md bg-gray-100 px-2.5 py-2 text-gray-700">
          <span className="font-semibold">생성 화면에 없는 필드{dropInvalid ? ' (제외하고 생성)' : ''}:</span> {notOnScreen.map((f) => fieldLabel(f)).join(', ')}
        </p>
      ) : null}
      <p className="text-gray-400">
        Scope of Change → {data.scopeOfChangeField ? <code>{data.scopeOfChangeField}</code> : '필드 없음 (제외)'}
      </p>
    </div>
  )
}

export default function InitiativeCreateDialog({ open, form, missingCount, errorCount, defaultJiraId, previousKey, onClose, onCreated }: Props) {
  const [adId, setAdId] = useState(defaultJiraId)
  const [password, setPassword] = useState('')
  const [modeChoice, setMode] = useState<'ad' | 'token' | null>(null)
  const [dropInvalid, setDropInvalid] = useState(true)
  const [copied, setCopied] = useState(false)
  const localPayload = useMemo(() => buildInitiativePayload(form), [form])
  const payloadKey = useMemo(() => JSON.stringify(localPayload), [localPayload])

  const preflight = useQuery({
    queryKey: ['initiative-create-preflight', payloadKey],
    queryFn: () => initiativeCreateApi.preflight(localPayload.fields as Record<string, unknown>),
    enabled: open,
    retry: false,
    staleTime: 60 * 1000,
  })
  const tokenAvailable = Boolean(preflight.data?.auth.token)
  const mode = modeChoice ?? (tokenAvailable ? 'token' : 'ad')

  const create = useMutation({
    mutationFn: () =>
      initiativeCreateApi.create({
        fields: localPayload.fields as Record<string, unknown>,
        auth: mode === 'ad' ? { mode, jiraId: adId.trim(), password } : { mode },
        dropInvalid,
      }),
    onSuccess: (result) => {
      setPassword('')
      onCreated?.(result)
    },
  })

  useEffect(() => {
    if (!open) {
      setPassword('')
      setCopied(false)
      create.reset()
    } else if (!adId) {
      setAdId(defaultJiraId)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && !create.isPending && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose, create.isPending])

  const payloadText = useMemo(
    () => JSON.stringify(preflight.data ? { fields: preflight.data.fields } : localPayload, null, 2),
    [preflight.data, localPayload]
  )

  if (!open) return null
  const blocked = missingCount > 0 || errorCount > 0
  const canSubmit = !create.isPending && !create.data && (mode === 'token' ? tokenAvailable : Boolean(adId.trim() && password))
  const createErr = create.error ? initiativeCreateError(create.error) : null
  const preflightErr = preflight.error ? initiativeCreateError(preflight.error).message : null
  const result = create.data

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-gray-900/40 p-4 backdrop-blur-sm" onClick={() => !create.isPending && onClose()}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Initiative 생성 검토"
        className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="flex items-center gap-3 border-b border-surface-border px-6 py-4">
          <div>
            <h2 className="text-base font-bold text-gray-900">Initiative 생성 검토</h2>
            <p className="text-xs text-gray-500">TVPLAT · Initiative · label Created_By_Davis</p>
          </div>
          <button type="button" onClick={onClose} disabled={create.isPending} className="ml-auto rounded-lg p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-700" aria-label="닫기">
            <X size={18} />
          </button>
        </header>

        <div className="grid flex-1 gap-0 overflow-hidden md:grid-cols-[340px_1fr]">
          <div className="space-y-4 overflow-y-auto border-b border-surface-border p-6 md:border-b-0 md:border-r">
            {result ? (
              <div className="space-y-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900" data-testid="create-result">
                <p className="flex items-center gap-1.5 text-sm font-bold">
                  <CheckCircle2 size={16} /> {result.key} 생성됨
                </p>
                <a href={result.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-semibold text-emerald-700 underline">
                  Jira에서 열기 <ExternalLink size={12} />
                </a>
                <p className="text-[11px] text-emerald-700">경유: {result.via} · 전송 필드 {result.sentFields.length}개</p>
                <p className="text-[11px] text-emerald-800" data-testid="assignee-note">
                  {result.droppedFields.some((d) => d.field === 'assignee')
                    ? 'Unassigned 지정이 빠져 Jira 기본 담당자 규칙이 적용됐을 수 있습니다 — Jira에서 Assignee를 확인하세요.'
                    : 'Assignee는 Unassigned — Jira 페이지에서 Initiative Owner를 지정하세요.'}
                </p>
                {result.droppedFields.length > 0 ? (
                  <div className="rounded-md bg-white/70 px-2 py-1.5 text-amber-900">
                    <p className="font-semibold">빠진 필드 — Jira에서 직접 입력하세요</p>
                    <ul className="list-disc pl-4">
                      {result.droppedFields.map((d) => (
                        <li key={d.field}>
                          {fieldLabel(d.field)}: {d.reason}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {result.warnings.map((w) => (
                  <p key={w} className="text-[11px] text-amber-800">{w}</p>
                ))}
              </div>
            ) : previousKey ? (
              <div className="flex gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800" data-testid="duplicate-warning">
                <AlertTriangle size={15} className="mt-0.5 shrink-0" />
                <span>
                  이 초안으로 <b>{previousKey}</b>를 이미 생성했습니다. 다시 생성하면 새 Initiative가 하나 더 만들어집니다.
                </span>
              </div>
            ) : blocked ? (
              <div className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                <AlertTriangle size={15} className="mt-0.5 shrink-0" />
                <span>
                  필수 누락 {missingCount}건 · 규칙 오류 {errorCount}건이 남아 있습니다. DRAFTING 상태로 생성은 가능하지만 PO Review 전에 보완하세요.
                </span>
              </div>
            ) : (
              <div className="flex gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-800">
                <CheckCircle2 size={15} className="mt-0.5 shrink-0" /> 모든 필수 항목과 규칙을 통과했습니다.
              </div>
            )}

            <div>
              <p className="mb-2 text-[13px] font-semibold text-gray-800">Jira 사전 검증</p>
              <PreflightPanel data={preflight.data} loading={preflight.isLoading} error={preflightErr} dropInvalid={dropInvalid} />
            </div>

            {!result ? (
              <div>
                <p className="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-gray-800">
                  <KeyRound size={13} /> Jira 인증
                </p>
                {tokenAvailable ? (
                  <div className="mb-2 flex gap-1 rounded-lg bg-gray-100 p-1 text-xs">
                    {(['token', 'ad'] as const).map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => setMode(m)}
                        className={clsx('flex-1 rounded-md px-2 py-1 font-medium', mode === m ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-500')}
                      >
                        {m === 'ad' ? '내 AD 계정' : 'BE 토큰 (TVJIRA_API_TOKEN)'}
                      </button>
                    ))}
                  </div>
                ) : null}
                {mode === 'ad' ? (
                  <div className="space-y-2">
                    <input className={inputClass} value={adId} onChange={(e) => setAdId(e.target.value)} placeholder="AD ID" autoComplete="username" aria-label="AD ID" />
                    <input
                      className={inputClass}
                      type="password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Password"
                      autoComplete="current-password"
                      aria-label="AD Password"
                    />
                    <p className="text-[11px] leading-relaxed text-gray-400">
                      {preflight.data?.auth.adVia === 'tvjira-basic' ? 'TV Jira에 직접' : 'Davis(davis-db-api)를 거쳐'} 내 계정으로 생성합니다. 비밀번호는 생성 요청에만 쓰이고 저장되지 않습니다.
                    </p>
                  </div>
                ) : (
                  <p className="text-[11px] text-gray-500" data-testid="token-mode-note">
                    BE의 TVJIRA_API_TOKEN 계정으로 생성합니다. 비밀번호는 필요 없고, Reporter는 토큰 소유자가 됩니다.
                  </p>
                )}
                <label className="mt-3 flex items-start gap-2 text-[11px] text-gray-600">
                  <input type="checkbox" className="mt-0.5" checked={dropInvalid} onChange={(e) => setDropInvalid(e.target.checked)} />
                  <span>화면에 없거나 Jira가 거부한 필드는 빼고 생성 (빠진 필드는 결과에 표시)</span>
                </label>
              </div>
            ) : null}

            {createErr ? (
              <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800" role="alert">
                <p className="font-semibold">생성 실패{createErr.status ? ` (HTTP ${createErr.status})` : ''}</p>
                <p className="mt-0.5 break-words">{createErr.message}</p>
                {Object.keys(createErr.fieldErrors).length > 0 ? (
                  <ul className="mt-1 list-disc pl-4">
                    {Object.entries(createErr.fieldErrors).map(([k, v]) => (
                      <li key={k}>
                        {fieldLabel(k)}: {v}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}
          </div>

          <div className="flex min-h-0 flex-col bg-gray-950">
            <div className="flex items-center justify-between px-4 py-2 text-[11px] text-gray-400">
              <span className="font-mono">POST /rest/api/2/issue {preflight.data ? '· BE 검증 후' : ''}</span>
              <button
                type="button"
                onClick={() => {
                  void navigator.clipboard?.writeText(payloadText)
                  setCopied(true)
                }}
                className="inline-flex items-center gap-1 rounded px-2 py-1 hover:bg-white/10 hover:text-white"
              >
                <Copy size={12} /> {copied ? '복사됨' : '복사'}
              </button>
            </div>
            <pre className="flex-1 overflow-auto px-4 pb-4 font-mono text-[11px] leading-relaxed text-emerald-200">{payloadText}</pre>
          </div>
        </div>

        <footer className="flex items-center justify-end gap-2 border-t border-surface-border px-6 py-3">
          <button type="button" onClick={onClose} disabled={create.isPending} className="rounded-lg px-4 py-2 text-sm font-medium text-gray-600 hover:bg-gray-100">
            {result ? '닫기' : '계속 작성'}
          </button>
          {!result ? (
            <button
              type="button"
              disabled={!canSubmit}
              onClick={() => create.mutate()}
              className={clsx(
                'inline-flex items-center gap-1.5 rounded-lg px-5 py-2 text-sm font-semibold text-white shadow-sm transition disabled:cursor-not-allowed disabled:opacity-40',
                blocked ? 'bg-gray-900 hover:bg-gray-800' : 'bg-lg-red hover:bg-lg-red-mid'
              )}
            >
              {create.isPending ? <Loader2 size={14} className="animate-spin" /> : null}
              {blocked ? 'DRAFTING으로 TVPLAT에 생성' : 'TVPLAT에 Initiative 생성'}
            </button>
          ) : null}
        </footer>
      </div>
    </div>
  )
}
