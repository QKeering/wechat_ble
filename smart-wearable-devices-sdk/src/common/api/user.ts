// GET 的参数必须放在 options.params（luch-request 只接收两个参数），
// 否则查询参数和第三个 config 参数都会被静默忽略。
export const getUserInfo = (params?: any, config = {}) =>
  uni.$uv.http.get('/app/user/getInfo', { ...config, params: params || {} });

export const updateUserInfo = (params: any, config = {}) => uni.$uv.http.put('/app/user/update', params, config);

export const getGoalInfo = (params?: any, config = {}) =>
  uni.$uv.http.get('/app/user/goal/getInfo', { ...config, params: params || {} });

export const updateGoalInfo = (params: any, config = {}) => uni.$uv.http.put('/app/user/goal/update', params, config);

// 注销当前登录账号：后端从 Authorization 解析用户，无需业务参数。
export const cancelAccount = (params: any = {}, config = {}) => uni.$uv.http.post('/app/user/cancelAccount', params, config);
