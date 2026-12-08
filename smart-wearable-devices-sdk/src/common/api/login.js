/**
 * 微信登录
 */
export const wxLogin = (params, config = {}) => {
  const openIdCode = String(params?.openIdCode || params?.openidCode || '').trim();
  return uni.$uv.http.post(`/app/login/wxLogin?openIdCode=${encodeURIComponent(openIdCode)}`, {}, config);
};
/**
 * 小程序手机号登录
 */
export const wechatLogin = (params, config = {}) => uni.$uv.http.post('/app/login/wechatLogin', params, config);
/**
 * 手机号+验证码登录
 */
export const phoneLogin = (params, config = {}) => uni.$uv.http.post('/app/login/phoneLogin', params, config);
/**
 * 获取手机号验证码
 */
export const getPhoneCode = (params, config = {}) => uni.$uv.http.post('/app/login/getPhoneCode', params, config);
/**
 * 获取隐私政策
 * App 端（APP-PLUS）使用商店公开的隐私政策（APP_STORE_PRIVACY），与 Play/App Store
 * 上填写的隐私政策 URL 保持一致；小程序端继续使用 APP_SYSTEM_PRIVACY。
 */
export const privacyPolicy = (params, config = {}) => {
  // #ifdef APP-PLUS
  return uni.$uv.http.get('/app/login/privacyPolicy', {
    ...config,
    params: { ...(params || {}), scope: 'app' }
  });
  // #endif
  // #ifndef APP-PLUS
  return uni.$uv.http.get('/app/login/privacyPolicy', { ...config, params: params || {} });
  // #endif
};
/**
 * 获取用户协议
 * App 端（APP-PLUS）使用 App/小程序通用协议（APP_STORE_USER_AGREEMENT），
 * 小程序端继续使用 APP_SYSTEM_USER。
 */
export const userAgreement = (params, config = {}) => {
  // #ifdef APP-PLUS
  return uni.$uv.http.get('/app/login/userAgreement', {
    ...config,
    params: { ...(params || {}), scope: 'app' }
  });
  // #endif
  // #ifndef APP-PLUS
  return uni.$uv.http.get('/app/login/userAgreement', { ...config, params: params || {} });
  // #endif
};
