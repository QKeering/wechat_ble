import request from '@/utils/request'

// 查询用户列表
export function listUser(query) {
  return request({
    url: '/admin/user/list',
    method: 'get',
    params: query
  })
}

// 查询用户详细
export function getUser(id) {
  return request({
    url: '/admin/user/' + id,
    method: 'get'
  })
}

// 新增用户
export function addUser(data) {
  return request({
    url: '/admin/user',
    method: 'post',
    data: data
  })
}

// 修改用户
export function updateUser(data) {
  return request({
    url: '/admin/user',
    method: 'put',
    data: data
  })
}

// 删除用户
export function delUser(id) {
  return request({
    url: '/admin/user/' + id,
    method: 'delete'
  })
}

// 用户状态修改
export function changeUserStatus(id, status) {
  const data = {
    id,
    status
  }
  return request({
    url: '/admin/user/changeStatus',
    method: 'put',
    data: data
  })
}

// 获取用户最新健康数据
export function getUserHealthData(userId) {
  return request({
    url: '/admin/user/latestHealthData/' + userId,
    method: 'get'
  })
}

// 获取用户历史健康数据
export function getUserHealthDataHistory(query) {
  return request({
    url: '/admin/user/historyHealthData',
    method: 'get',
    params: query
  })
}

// 重新解析用户原始健康数据
export function repairUserHealthRawToday(data) {
  return request({
    url: '/admin/user/healthData/repairRawToday',
    method: 'post',
    data
  })
}

// 按用户和日期重新解析原始健康数据
export function repairUserHealthRawByDate(data) {
  return request({
    url: '/admin/user/healthData/repairRawByDate',
    method: 'post',
    data
  })
}

// 查询设备原始帧数据（真正的 BLE raw_hex）
export function getUserHealthRawFrames(query) {
  return request({
    url: '/admin/user/healthData/rawFrames',
    method: 'get',
    params: query
  })
}

export function getUserBatteryLogList(query) {
  return request({
    url: '/admin/user/batteryLog/list',
    method: 'get',
    params: query
  })
}

export function getUserMeasurementAnomalyList(query) {
  return request({
    url: '/admin/user/measurementAnomaly/list',
    method: 'get',
    params: query
  })
}

export function importL19Inventory(data) {
  return request({
    url: '/admin/l19Usage/importInventory',
    method: 'post',
    data,
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

export function getL19UsageSummary(query) {
  return request({
    url: '/admin/l19Usage/summary',
    method: 'get',
    params: query
  })
}

export function getL19UsageDaily(query) {
  return request({
    url: '/admin/l19Usage/daily',
    method: 'get',
    params: query
  })
}

export function getL19UsageDevices(query) {
  return request({
    url: '/admin/l19Usage/devices',
    method: 'get',
    params: query
  })
}
