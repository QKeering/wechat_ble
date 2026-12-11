<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { ref, watch, onUnmounted } from 'vue';
import { useI18n } from '@/i18n';
import { onShow, onHide } from '@dcloudio/uni-app';
import { useUserStore } from '@/stores/user';
import V2XiaoqingManage from './V2XiaoqingManage.vue';

defineProps<{ association?: boolean }>();
type Connection = { state: 'configured' | 'not_configured'; corpId: string; url: string };
const { t } = useI18n();
const user = useUserStore(), connection = ref<Connection | null>(null);
const loading = ref(false), opening = ref(false), message = ref('');
const attempt=ref<'none'|'requested'|'accepted'|'failed'|'returned'>('none');let pendingReturn=false;
const owner = () => JSON.stringify([user.userInfo?.id, user.token]);
let revision = 0, verifiedOwner = '';
function clear() { revision++; verifiedOwner = ''; connection.value = null; loading.value = false; opening.value = false; message.value = ''; }
async function load() {
  clear();
  if (!user.token) { message.value = t('请登录后核对小轻服务资格'); return; }
  const id = revision, session = owner(); loading.value = true;
  try {
    const value: any = await (uni as any).$uv.http.get('/h5/xiaoqing/v3/wechat-connection', {}, { custom: { toast: false, catch: true } });
    if (id !== revision || session !== owner()) return;
    if (!['configured', 'not_configured'].includes(value?.state)||value.accountAssociation!=='not_verified'||value.healthSharing!==false||value.subscription!=='not_requested'||value.delivery!=='unknown'||(value.state==='not_configured'&&(value.corpId!==''||value.url!==''))) throw Error(t('尚未获得明确连接状态'));
    if (value.state === 'configured' && (typeof value.corpId!=='string'||typeof value.url!=='string'||!/^ww[a-zA-Z0-9]{8,64}$/.test(value.corpId) || !/^https:\/\/work\.weixin\.qq\.com\/kfid\/[a-zA-Z0-9_-]+$/.test(value.url))) throw Error(t('客服入口暂不可用'));
    connection.value = value; verifiedOwner = session;
  } catch { if (id === revision) message.value = t('连接配置或服务资格暂未确认，请重试或查看申请状态'); }
  finally { if (id === revision) loading.value = false; }
}
function openNative() {
  if (opening.value || verifiedOwner !== owner() || connection.value?.state !== 'configured') return;
  try{
   if (typeof uni.openCustomerServiceChat !== 'function' || typeof uni.canIUse !== 'function' || uni.canIUse('openCustomerServiceChat')!==true) {
    message.value = t('当前微信环境不支持此入口，请继续在小程序使用小轻'); return;
   }
  }catch{message.value=t('微信客服能力暂未确认，请稍后重试或继续在小程序使用小轻');return;}
  const id = revision; opening.value = true; message.value = '';attempt.value='requested';
  // User tap only; the request carries no health payload or message card.
  try{
   uni.openCustomerServiceChat({ corpId: connection.value.corpId, extInfo: { url: connection.value.url }, showMessageCard: false,
    success: () => { if (id === revision){attempt.value='accepted';message.value = t('微信已受理打开请求；不代表消息已发送或账号已关联');} },
    fail: () => { if (id === revision){attempt.value='failed';message.value = t('微信客服未打开，请重试；仍可回到小程序交流');} },
    complete: () => { if (id === revision) opening.value = false; }
   });
  }catch{if(id===revision){attempt.value='failed';opening.value=false;message.value=t('微信客服未打开，可重试或继续使用小程序');}}
}
function resume(){if(pendingReturn){attempt.value='returned';pendingReturn=false;}void load();}
function hide(){pendingReturn=attempt.value==='requested'||attempt.value==='accepted';clear();}
function connectionStatus(){
 if(loading.value)return t('正在核对');
 if(!connection.value)return t('尚未确认');
 if(connection.value.state==='not_configured')return t('暂未开放');
 return attempt.value==='returned'?t('已返回，关联未核验'):attempt.value==='accepted'?t('微信已受理打开请求'):attempt.value==='requested'?t('打开结果待确认'):attempt.value==='failed'?t('上次未能打开'):t('已配置，尚未打开');
}

const go = (url: string) => uni.navigateTo({ url });
watch(owner,()=>{attempt.value='none';pendingReturn=false;void load();},{flush:'sync'});
onShow(resume);onHide(hide);onUnmounted(clear);
</script>

<template>
  <view>
    <template v-if="association">
      <text class="heading">{{ t('回到这次记录前，') }}<br/>{{ t('先确认是你。') }}</text>
      <text class="copy">{{ t('身份、服务资格与本次资料范围分别核验。客服链接不携带可直接读取的健康详情。') }}</text>
      <view class="row"><text>{{ t('小程序账号') }}</text><text>{{ user.token ? t('当前已登录') : t('尚未登录') }}</text></view>
      <view class="row"><text>{{ t('微信客服账号关联') }}</text><text>{{ t('尚未核验') }}</text></view>
      <text class="copy">{{ t('打开客服不等于关联健康账号，也不授权读取记录。返回后，请选择话题并重新核对本次范围。') }}</text>
      <view class="scope-pending"><text class="scope-title">{{ t('尚未指定本次记录') }}</text><text class="copy">{{ t('请进入资料范围选择，核对记录日期、项目与用途后再确认。查看账号资料不会自动授权健康记录。') }}</text></view>
      <V2XiaoqingManage scope-only/>
      <button @tap="go('/pagesA/mines/profile')">{{ t('核对个人资料 ›') }}</button>
    </template>
    <template v-else>
      <view class="identity"><image src="@/pagesA/static/xiaoqing-identity.png" mode="aspectFit" :aria-label="t('小轻形象')"/><view><text class="identity-name">{{ t('小轻') }}</text><text class="identity-caption">{{ t('女性健康智能体闺蜜') }}</text></view></view>
      <text class="heading">{{ t('多一个连接，') }}<br/>{{ t('节奏仍由你决定。') }}</text>
      <text class="copy">{{ t('通过微信客服继续轻量交流；图表、资料授权和正式计划回到小程序。这是客服连接，不是添加个人微信好友。') }}</text>
      <view class="row"><text>{{ t('微信客服入口') }}</text><text>{{connectionStatus()}}</text></view>
      <text v-if="attempt==='returned'" class="copy">{{ t('已回到小程序。微信账号关联尚未核验；继续解释前，请重新确认话题与资料范围。') }}</text><button class="primary" :disabled="loading || opening || connection?.state !== 'configured'" @tap="openNative">{{ opening ? t('正在打开…') : t('打开微信客服') }}</button>
      <text v-if="connection?.state === 'not_configured'" class="copy">{{ t('客服入口尚未配置，可继续在小程序交流，不影响已有记录。') }}</text>
      <button @tap="go('/pagesA/mines/v2Center?section=association')">{{ t('账号关联与本次范围 ›') }}</button>
    </template>
    <text v-if="message" class="copy" role="status">{{ message }}</text>
    <button :disabled="loading || opening" @tap="load">{{ t('重新核对连接状态 ›') }}</button>
    <button @tap="go('/pagesA/mines/aiService')">{{ t('继续在小程序使用小轻 ›') }}</button>
    <text class="copy">{{ t('没有默认订阅消息，也不自动发送健康记录或承诺无限主动推送。') }}</text>
  </view>
</template>

<style scoped>
.scope-pending{margin:32rpx 0;padding:28rpx;border-radius:24rpx;background:rgba(255,255,255,.78)}.scope-title{display:block;font-size:var(--v2-body-size,32rpx);color:#163348;line-height:1.7}.scope-pending .copy{margin:12rpx 0 0}
.identity{display:flex;align-items:center;gap:24rpx;margin:42rpx 0 24rpx}.identity image{width:88rpx;height:88rpx;flex-shrink:0}.identity-name,.identity-caption{display:block;color:#163348;line-height:1.7}.identity-name{font-size:var(--v2-body-size,32rpx);font-weight:600}.identity-caption{font-size:var(--v2-caption-size,26rpx);color:#526b7c}
.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,40rpx);line-height:1.65;margin:32rpx 0}
.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,27rpx);line-height:1.85;margin:24rpx 0;overflow-wrap:anywhere}
.row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:24rpx;font-size:var(--v2-body-size,28rpx);min-height:48px;border-bottom:1rpx solid #dce5eb}
button{height:auto;white-space:normal;overflow-wrap:anywhere;box-sizing:border-box;max-width:100%;background:transparent;color:#225b83;font-size:var(--v2-body-size,28rpx);line-height:1.7;min-height:44px;margin:24rpx 0;text-align:left}
button::after{border:0}button[disabled]{opacity:.55}.primary{background:#d5e7f3;border-radius:24rpx;padding:26rpx;text-align:center}
</style>
