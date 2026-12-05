import axios from 'axios'
import type {
  AgentLogResponse,
  AgentStatusSummary,
  ClientDetailResponse,
  ClientSummary,
  ComplianceValidationResponse,
  DashboardSummary,
  ExecutedOrderResponse,
  MarketPricePoint,
  PortfolioPerformanceResponse,
  SimStatusResponse,
  SystemReportResponse,
} from '../types/api'

const baseURL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

export const api = axios.create({
  baseURL,
  timeout: 30000,
})

export const formatCurrency = (val: string | number): string => {
  const num = Number(val)
  if (!Number.isFinite(num)) return '$0.00'
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: 2,
  }).format(num)
}

export const apmsApi = {
  getDashboardSummary: async (simRunId?: string) =>
    (await api.get<DashboardSummary>('/dashboard/summary', { params: { sim_run_id: simRunId } })).data,

  getClients: async (riskTolerance?: string) =>
    (await api.get<ClientSummary[]>('/clients', { params: { risk_tolerance: riskTolerance || undefined } })).data,

  getClientDetail: async (clientId: string) =>
    (await api.get<ClientDetailResponse>(`/clients/${clientId}`)).data,

  getClientPerformance: async (clientId: string) =>
    (await api.get<PortfolioPerformanceResponse>(`/portfolios/${clientId}/performance`)).data,

  getClientReport: async (clientId: string) =>
    (await api.get(`/reports/client/${clientId}`)).data,

  getSimulations: async () => (await api.get<SimStatusResponse[]>('/simulations')).data,

  createSimulation: async (payload: {
    name: string
    seed: number
    total_days: number
    num_clients: number
    auto_start?: boolean
  }) => (await api.post<SimStatusResponse>('/simulations', payload)).data,

  startSimulation: async (simId: string) =>
    (await api.post<SimStatusResponse>(`/simulations/${simId}/start`)).data,

  pauseSimulation: async (simId: string) =>
    (await api.post<SimStatusResponse>(`/simulations/${simId}/pause`)).data,

  resumeSimulation: async (simId: string) =>
    (await api.post<SimStatusResponse>(`/simulations/${simId}/resume`)).data,

  resetSimulation: async (simId: string) =>
    (await api.post<SimStatusResponse>(`/simulations/${simId}/reset`)).data,

  getAgentsStatus: async (simRunId?: string) =>
    (await api.get<AgentStatusSummary[]>('/agents/status', { params: { sim_run_id: simRunId } })).data,

  getAgentLogs: async (simRunId?: string, limit = 80) =>
    (await api.get<AgentLogResponse[]>('/agents/logs', { params: { sim_run_id: simRunId, limit } })).data,

  getComplianceValidations: async (decision?: string, limit = 200) =>
    (await api.get<ComplianceValidationResponse[]>('/compliance/validations', { params: { decision: decision || undefined, limit } })).data,

  getExecutions: async (clientId?: string, limit = 200) =>
    (await api.get<ExecutedOrderResponse[]>('/executions', { params: { client_id: clientId, limit } })).data,

  getSystemReport: async (simId: string) =>
    (await api.get<SystemReportResponse>(`/reports/simulation/${simId}`)).data,

  getMarketPrices: async (symbol: string, simRunId?: string) =>
    (await api.get<MarketPricePoint[]>('/market/prices', { params: { symbol, sim_run_id: simRunId, limit: 600 } })).data,
}
