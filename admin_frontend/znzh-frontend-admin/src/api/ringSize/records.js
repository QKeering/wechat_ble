import request from '@/utils/request'

export function listRingSizeRecords(query) {
  return request({
    url: '/admin/ring-size/records/list',
    method: 'get',
    params: query
  })
}

export function getRingSizeRecord(id) {
  return request({
    url: '/admin/ring-size/records/' + id,
    method: 'get'
  })
}

export function exportRingSizeRecords(query) {
  return request({
    url: '/admin/ring-size/records/export',
    method: 'get',
    params: query,
    responseType: 'blob'
  })
}
