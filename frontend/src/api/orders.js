import { request, USE_MOCKS } from './client'
import { mockApi } from './mocks'

const real = {
  placeOrder: (poolId) => request(`/orders/${poolId}/place`, { method: 'POST' }),
  track: (orderId) => request(`/orders/${orderId}/track`),
  suggestions: (cid) => request(`/suggestions/${cid}`),
  menu: (rid) => request(`/restaurants/${rid}/menu`),
  agentTurn: (cid, body) => request(`/circles/${cid}/agent`, { method: 'POST', body }),
}
export const ordersApi = USE_MOCKS
  ? { menu: mockApi.menu, placeOrder: mockApi.placeOrder, track: mockApi.track, suggestions: mockApi.suggestions, agentTurn: mockApi.agentTurn }
  : real
