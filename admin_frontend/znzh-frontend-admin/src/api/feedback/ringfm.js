import request from '@/utils/request'

export function listRingfmFeedback(query) {
  return request({
    url: '/admin/ringfm/feedback/list',
    method: 'get',
    params: query
  })
}

export function exportRingfmFeedback(query) {
  return request({
    url: '/admin/ringfm/feedback/export',
    method: 'get',
    params: query,
    responseType: 'blob'
  })
}
