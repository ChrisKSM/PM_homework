import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { initiativeOrgApi } from '../api/initiativeOrgApi'
import type { DirectoryUser } from '../data/initiativeTemplate'
import {
  buildDirectory,
  DEFAULT_PO_JIRA_ID,
  MOCK_CURRENT_USER,
  MOCK_DEFAULT_PO,
  MOCK_DIRECTORY,
  MOCK_ORG_TEAMS,
  MOCK_TEAM_ORGANIZATIONS,
  parseOrganization,
  REPORTER_JIRA_ID,
  type OrgTeam,
  type TeamOrganization,
} from '../data/initiativeOrg'

export type InitiativeOrgSourceKind = 'davis' | 'mock' | 'loading'

export interface InitiativeOrgState {
  source: InitiativeOrgSourceKind
  /** mock 폴백 사유 (BE 응답 detail) */
  note: string | null
  teams: OrgTeam[]
  directory: DirectoryUser[]
  partsByTeam: Record<string, TeamOrganization>
  fetchParts?: (team: string) => Promise<TeamOrganization>
  currentUser: DirectoryUser
  defaultPo: DirectoryUser
}

function errorDetail(e: unknown): string {
  const err = e as { response?: { status?: number; data?: { detail?: unknown } }; message?: string }
  const detail = err?.response?.data?.detail
  const status = err?.response?.status
  const text = typeof detail === 'string' ? detail : err?.message || '조직 API 호출 실패'
  return status ? `HTTP ${status} · ${text}` : text
}

/** davis-db-api 조직(BE 프록시) — 실패 시 mock 조직으로 폴백 */
export function useInitiativeOrg(): InitiativeOrgState {
  const q = useQuery({
    queryKey: ['initiative-org-teams'],
    queryFn: initiativeOrgApi.getTeams,
    staleTime: 10 * 60 * 1000,
    retry: false,
    refetchOnWindowFocus: false,
  })

  return useMemo<InitiativeOrgState>(() => {
    const teams = q.data ? parseOrganization(q.data.organization) : []
    if (teams.length > 0) {
      const directory = buildDirectory(teams)
      const find = (id: string) => directory.find((u) => u.name === id)
      return {
        source: 'davis',
        note: null,
        teams,
        directory,
        partsByTeam: {},
        fetchParts: initiativeOrgApi.getTeamParts,
        currentUser: find(REPORTER_JIRA_ID) ?? { ...MOCK_CURRENT_USER, team: '' },
        defaultPo: find(DEFAULT_PO_JIRA_ID) ?? MOCK_DEFAULT_PO,
      }
    }
    return {
      source: q.isLoading ? 'loading' : 'mock',
      note: q.isError ? errorDetail(q.error) : q.data ? '조직 응답이 비어 있음' : null,
      teams: MOCK_ORG_TEAMS,
      directory: MOCK_DIRECTORY,
      partsByTeam: MOCK_TEAM_ORGANIZATIONS,
      currentUser: MOCK_CURRENT_USER,
      defaultPo: MOCK_DEFAULT_PO,
    }
  }, [q.data, q.error, q.isError, q.isLoading])
}
