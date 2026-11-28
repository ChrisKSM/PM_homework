import client from './client'
import type { RpsOrganizationResponse, TeamOrganization } from '../data/initiativeOrg'

export interface InitiativeOrgTeamsResponse {
  source: string
  organization: RpsOrganizationResponse
}

export interface InitiativeOrgPartsResponse extends TeamOrganization {
  source: string
  team: string
}

/** BE → davis-db-api `/rps/organization`, `/mongodb/team_organizations/{team}` 프록시 */
export const initiativeOrgApi = {
  getTeams: () => client.get<InitiativeOrgTeamsResponse>('/initiative/org/teams').then((r) => r.data),
  getTeamParts: (team: string) =>
    client
      .get<InitiativeOrgPartsResponse>(`/initiative/org/teams/${encodeURIComponent(team)}/parts`)
      .then((r) => ({ parts: r.data.parts ?? {}, team_staff: r.data.team_staff ?? [] }) as TeamOrganization),
}
