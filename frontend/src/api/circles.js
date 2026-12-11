import { request, USE_MOCKS } from './client'
import { mockApi } from './mocks'

const real = {
  getRoot: () => request('/'),
  getStatus: (cid) => request(`/circles/${cid}/status`),
  signal: (cid, body) => request(`/circles/${cid}/signal`, { method: 'POST', body }),
  propose: (cid, opts) => request(`/circles/${cid}/propose`, { method: 'POST', body: opts && Object.keys(opts).length ? opts : undefined }),
  approve: (pid, body) => request(`/proposals/${pid}/approve`, { method: 'POST', body }),
  matchPool: (body) => request('/pools/match', { method: 'POST', body }),
  economics: (cid) => request(`/circles/${cid}/economics`),
  reset: () => request('/dev/reset', { method: 'POST' }),
}
export const circlesApi = USE_MOCKS ? mockApi : real
