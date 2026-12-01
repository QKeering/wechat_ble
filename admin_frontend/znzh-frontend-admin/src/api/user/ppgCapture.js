import request from '@/utils/request'
export const listPpgCaptures = params => request({ url: '/admin/user/healthData/ppgCaptures', method: 'get', params })
export const getPpgCapture = (id, userId) => request({ url: '/admin/user/healthData/ppgCaptures/' + encodeURIComponent(id), method: 'get', params: { userId } })
