<script setup lang="ts">
import '@/pages/family/i18n/pack';
import { useI18n } from '@/i18n';
import {validFamilyRows} from './familyContract';
import { useAppearancePage } from '@/appearance/useAppearance';
import V13Header from '@/appearance/V13Header.vue';
import {optionalNumber,durationParts} from '@/appearance/preferences';
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const { t } = useI18n();
const {displayStyle,motionClass}=useDisplayPreferences();
const { isV13 } = useAppearancePage();
import { computed, ref, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import { onLoad, onPullDownRefresh, onShow, onUnload } from '@dcloudio/uni-app'
import { openPermissionSettings } from '@/utils/permissionSettings';
import {
  acceptFamilyInvite,
  getFamilyDashboard,
  getFamilyHome,
  getFamilyInvitePreview,
  getFamilyInvites,
  getFamilyRelationDashboard,
  updateFamilyRelation,
  type FamilyInvitePreview,
} from '@/common/api/family'
import { formatBleErrorMessage } from '@/utils/bleError'

type AnyRecord = Record<string, any>
const user=useUserStore();
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
let pageRevision=0,dashboardRevision=0,inviteRevision=0;
const dashboardFailed=ref(false),sharingInfo=ref(false),manageOpen=ref(false);
const login=()=>uni.navigateTo({url:'/pages/login/login'});
const privacy=()=>uni.navigateTo({url:'/pagesA/mines/v2Center?section=privacy'});
const home = ref<AnyRecord>({ members: [] })
const pendingInvites = ref<AnyRecord[]>([])
const selectedId = ref<number | string | null>(null)
const dashboard = ref<AnyRecord>({})
const loading = ref(false)
const dashboardLoading = ref(false)
const loadFailed = ref(false)
const inviteCode = ref('')
const invitePreview = ref<FamilyInvitePreview | null>(null)
const inviteLoading = ref(false)
const inviteSubmitting = ref(false)
const inviteError = ref('')
const remarkSubmitting = ref(false)

const unwrap = (value: any) => value?.data ?? value ?? {}
const members = computed<AnyRecord[]>(() => home.value?.members || [])
const familyScopeStatus=computed(()=>loading.value||loadFailed.value
 ?t('亲友关系与共享状态尚未确认，请重新读取后核对。')
 :pendingInvites.value.length
  ?t('有亲友邀请待你确认，尚未因此建立共享。')
  :!Array.isArray(home.value?.members)||!Array.isArray(home.value?.guardians)
 ?t('共享范围信息尚未完整提供，请在共享管理中核对。')
 :home.value.guardians.length
    ?t('当前没有可查看的亲友记录。已分享给谁，请在共享管理中核对。')
    :t('当前未关联亲友，没有共享任何健康记录。'));
const selectedMember = computed(() => members.value.find(item => String(item.id) === String(selectedId.value)) || members.value[0])
const normalizedInviteCode = computed(() => inviteCode.value.trim().toUpperCase())
const acceptDisabled = computed(() => (
  inviteLoading.value || inviteSubmitting.value || !normalizedInviteCode.value || invitePreview.value?.canAccept === false
))

function pickNumber(...values:any[]){return values.map(optionalNumber).find(value=>value!==null)??null;}

function readablePermission(member: AnyRecord) {
  if(member?.status !== 'active') return false
  const permissions = member?.permissions
  if (!permissions || typeof permissions !== 'object') return false
  return ['sleep','vitalSigns','motion','deviceStatus'].some(key => permissions[key] === true)
}

const summary = computed(() => {
  const data = dashboard.value || {}
  const member = selectedMember.value || {}
  const allowed=(key:string)=>member.status==='active'&&member.permissions?.[key]===true&&(!data.member||(data.member.status==='active'&&data.member.permissions?.[key]===true));
  const overview = data.summary || data.overview || {}
  const health = data.health || data.healthData || {}
  const metrics = data.member?.metrics || member.metrics || {}
  const sleep = data.sleep || health.sleep || {}
  const motion = data.motion || health.motion || {}
  const vital = data.vitalSign || data.vitals || health.vitalSign || {}
  const sleepMinutes = pickNumber(
    overview.sleepDuration,
    overview.sleepDurationMinutes,
    overview.sleepMinutes,
    overview.totalSleepMinutes,
    sleep.sleepDuration,
    sleep.sleepDurationMinutes,
    sleep.totalMinutes,
    sleep.sleepMinutes,
    metrics.sleepDuration,
    metrics.sleepMinutes
  )
  const sleepParts=durationParts(sleepMinutes!=null&&sleepMinutes<=1440?sleepMinutes:null);
  const stepCount=pickNumber(overview.totalSteps,overview.steps,motion.steps,metrics.steps);
  const connected=allowed('deviceStatus')?(data.device?.connected??member.connected??member.isConnected):null;
  return {
    sleep: !allowed('sleep')?t('未共享'):sleepParts?t('{hours}小时{minutes}分', { hours: sleepParts.hours, minutes: sleepParts.minutes }):'--',
    heartRate: allowed('vitalSigns')?pickNumber(overview.heartRateAvg,overview.heartRate, overview.avgHeartRate, vital.heartRate, vital.avgHeartRate, metrics.heartRate):null,
    spo2: allowed('vitalSigns')?pickNumber(overview.spo2Avg,overview.spo2, overview.avgSpo2, vital.spo2, vital.avgSpo2, metrics.spo2):null,
    steps: allowed('motion')&&stepCount!=null&&Number.isSafeInteger(stepCount)?stepCount:null,
    emotion: t('未共享自述感受，不从指标推断'),
    lastSync: allowed('deviceStatus')?(data.device?.lastSyncTime || member.lastSyncTime || member.syncTime || t('同步时间未确认')):t('未共享设备状态'),
    connected: connected===true,connectionText:connected===true?t('设备已连接'):connected===false?t('设备未连接'):t('连接状态未确认')
  }
})

const formatMetric = (value: number | null, suffix = '') => value === null ? '--' : `${Math.round(value)}${suffix}`

async function loadDashboard(member?: AnyRecord) {
  const id=++dashboardRevision,session=owner();
  dashboard.value={};dashboardFailed.value=false;
  if (!member || !readablePermission(member)) { dashboardLoading.value=false;return }
  dashboardLoading.value = true
  try {
    const result = member.relationId
      ? await getFamilyRelationDashboard(member.relationId)
      : await getFamilyDashboard({ memberId: member.id })
    if(id===dashboardRevision&&session===owner()){const value=unwrap(result);if(!value?.member||String(value.member.id)!==String(member.id)||(member.relationId&&String(value.member.relationId)!==String(member.relationId))||!value.member.permissions||typeof value.member.permissions!=='object'||Array.isArray(value.member.permissions))throw Error(t('亲友摘要对象未确认'));dashboard.value=value;}
  } catch { if(id===dashboardRevision&&session===owner())dashboardFailed.value=true }
  finally { if(id===dashboardRevision)dashboardLoading.value = false }
}

async function selectMember(member: AnyRecord) {
  selectedId.value = member.id
  await loadDashboard(member)
}

async function loadPage() {
  if(!user.token){loadFailed.value=false;uni.stopPullDownRefresh();return;}
  if (loading.value) return
  const id=++pageRevision,session=owner();
  loading.value = true
  loadFailed.value = false
  try {
    const [homeResult, inviteResult] = await Promise.all([getFamilyHome(), getFamilyInvites()])
    if(id!==pageRevision||session!==owner())return;
    const nextHome=unwrap(homeResult),inviteList=unwrap(inviteResult),invites=Array.isArray(inviteList)?inviteList:inviteList?.list;
    if(!validFamilyRows(nextHome?.members,'members')||!validFamilyRows(nextHome?.guardians,'guardians')||!validFamilyRows(invites,'invites'))throw Error(t('亲友关系返回不完整'));
    home.value = nextHome
    pendingInvites.value = invites.filter((item: AnyRecord) => {
      const status = String(item.status ?? item.statusText ?? '').toLowerCase()
      const isReceived = item.isReceived === true || item.direction === 'received'
      return isReceived && (status === '0' || status === 'pending' || status.includes('待处理') || status.includes('待接受'))
    })
    const target = members.value.find(item => String(item.id) === String(selectedId.value)) || members.value[0]
    selectedId.value = target?.id ?? null
    await loadDashboard(target)
  } catch {
    if(id===pageRevision)loadFailed.value = true
  } finally {
    if(id===pageRevision)loading.value = false
    uni.stopPullDownRefresh()
  }
}

function goBack(){const fallback=()=>uni.switchTab({url:'/pages/mine/mine'});try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}}
const goShare = () => uni.navigateTo({ url: '/pages/family/shareManage' })
const goCareDetail = () => {
  const member = selectedMember.value
  if (!member || !readablePermission(member)) return
  const params = [
    `memberId=${encodeURIComponent(String(member.id || ''))}`,
    `relationId=${encodeURIComponent(String(member.relationId || ''))}`,
    `name=${encodeURIComponent(String(member.name || member.nickname || t('亲友')))}`,
  ]
  uni.navigateTo({ url: `/pages/family/careDetail?${params.join('&')}` })
}

const safeDecode = (value: string) => {
  try { return decodeURIComponent(value) } catch { return value }
}

const parseInviteCode = (value: unknown) => {
  let raw = safeDecode(String(value || '').trim())
  const sceneMatch = raw.match(/(?:^|[?&])scene=([^&#]+)/i)
  if (sceneMatch?.[1]) raw = safeDecode(sceneMatch[1])
  const codeMatch = raw.match(/(?:^|[?&])(?:code|i)=([a-z0-9]+)/i)
  const code = (codeMatch?.[1] || (/^[a-z0-9]{6,16}$/i.test(raw) ? raw : '')).toUpperCase()
  return code
}

const loadInvitePreview = async (code = normalizedInviteCode.value) => {
  const revision=++inviteRevision,session=owner();
  const current=()=>revision===inviteRevision&&session===owner();
  const normalizedCode = parseInviteCode(code)
  invitePreview.value = null
  inviteError.value = ''
  if (!normalizedCode) {
    inviteError.value = t('请输入有效的邀请码')
    return
  }
  inviteCode.value = normalizedCode
  inviteLoading.value = true
  try {
    const preview = await getFamilyInvitePreview(normalizedCode)
    if (!current() || normalizedInviteCode.value !== normalizedCode) return
    invitePreview.value = preview
    if (invitePreview.value?.canAccept === false) {
      inviteError.value = invitePreview.value.disabledReason || t('当前邀请不可接受')
    }
  } catch {
    if(current()) inviteError.value = t('邀请码无效或已失效')
  } finally {
    if(current()) inviteLoading.value = false
  }
}

const confirmAcceptInvite = async (code = normalizedInviteCode.value) => {
  const session=owner();
  const normalizedCode = parseInviteCode(code)
  if (!normalizedCode || inviteSubmitting.value) return
  if (!invitePreview.value || invitePreview.value.inviteCode !== normalizedCode) {
    await loadInvitePreview(normalizedCode)
    return // Show the actual scope before a separate confirmation tap.
  }
  if (invitePreview.value.canAccept !== true) return
  const revision=inviteRevision;
  const current=()=>session===owner()&&revision===inviteRevision;
  inviteSubmitting.value = true
  try {
    await acceptFamilyInvite(normalizedCode)
    if(!current()) return
    uni.showToast({ title: t('已接受邀请'), icon: 'success' })
    inviteCode.value = ''
    invitePreview.value = null
    inviteError.value = ''
    await loadPage()
  } catch (error: any) {
    if(!current()) return
    uni.showToast({ title: formatBleErrorMessage(error, t('接受失败，请稍后重试')), icon: 'none' })
  } finally {
    if(current()) inviteSubmitting.value = false
  }
}

const acceptPendingInvite = async (invite: AnyRecord) => {
  const code = parseInviteCode(invite.inviteCode || invite.code)
  if (!code) {
    uni.showToast({ title: t('邀请信息不完整'), icon: 'none' })
    return
  }
  inviteCode.value = code
  await loadInvitePreview(code)
}

const editMemberRemark = () => {
  const member = selectedMember.value
  const relationId = Number(member?.relationId || 0)
  if (!member || !relationId || remarkSubmitting.value) {
    if (!relationId) uni.showToast({ title: t('当前关系暂不支持修改备注'), icon: 'none' })
    return
  }
  const currentName = String(member.name || member.nickname || '').trim()
  uni.showModal({
    title: t('修改家人备注'),
    editable: true,
    placeholderText: t('请输入家人备注'),
    content: currentName,
    confirmText: t('保存'),
    success: async (result: any) => {
      if (!result.confirm) return
      const displayName = String(result.content || '').trim()
      if (!displayName) {
        uni.showToast({ title: t('备注不能为空'), icon: 'none' })
        return
      }
      remarkSubmitting.value = true
      try {
        await updateFamilyRelation(relationId, { displayName })
        member.name = displayName
        uni.showToast({ title: t('备注已更新'), icon: 'success' })
      } catch (error: any) {
        uni.showToast({ title: formatBleErrorMessage(error, t('修改失败，请稍后重试')), icon: 'none' })
      } finally {
        remarkSubmitting.value = false
      }
    },
  })
}

const scanInviteCode = () => {
  uni.scanCode({
    onlyFromCamera: true,
    scanType: ['qrCode'],
    success: (result) => {
      const code = parseInviteCode(result.result || result.path)
      if (!code) {
        uni.showToast({ title: t('未识别到有效邀请'), icon: 'none' })
        return
      }
      inviteCode.value = code
      loadInvitePreview(code)
    },
    fail: (error) => {
      const errMsg = String((error as { errMsg?: string } | undefined)?.errMsg || '');
      if (/cancel/i.test(errMsg)) return;
      if (/auth\s*den(y|ied)/i.test(errMsg)) {
        // Android/iOS App 首次拒绝相机权限后，再点扫码不会弹系统框，必须引导去设置。
        uni.showModal({
          title: t('提示'),
          content: t('相机权限被拒绝，无法使用扫码功能'),
          confirmText: t('去设置'),
          success: (result) => {
            if (result.confirm) openPermissionSettings();
          }
        });
        return;
      }
      uni.showToast({ title: t('扫码失败，请重试'), icon: 'none' });
    },
  })
}
watch(owner,()=>{pageRevision++;dashboardRevision++;inviteRevision++;inviteLoading.value=false;inviteSubmitting.value=false;home.value={members:[]};dashboard.value={};pendingInvites.value=[];selectedId.value=null;inviteCode.value='';invitePreview.value=null;inviteError.value='';loading.value=false;dashboardLoading.value=false;dashboardFailed.value=false;void loadPage();},{flush:'sync'});
onUnload(()=>{pageRevision++;dashboardRevision++;inviteRevision++;});
onShow(loadPage)
onLoad((options) => {
  const code = parseInviteCode(options?.scene || options?.code || options?.i)
  if (!code) return
  inviteCode.value = code
  void loadInvitePreview(code)
})
onPullDownRefresh(loadPage)
</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('亲友关怀')" back :back-action="goBack" />
    <view v-else class="nav"><text class="back" @tap="goBack">‹</text><text class="nav-title">{{ t('亲友关怀') }}</text><view class="nav-space" /></view>

    <view v-if="isV13" class="family-intro"><text class="v13-copy">{{ t('亲友关怀') }} · {{ t('按授权共享') }}</text><text class="v13-heading">{{ t('关心一个人，') }}<br/>{{ t('先尊重彼此的范围。') }}</text><view v-if="!loading&&!loadFailed&&!members.length" class="family-scope-status"><text>{{user.token?familyScopeStatus:t('请先登录，再核对亲友关系与共享范围。')}}</text></view><button class="family-info" :aria-expanded="sharingInfo" @tap="sharingInfo=!sharingInfo">{{ t('邀请与共享需确认什么？') }} {{sharingInfo?'⌃':'⌄'}}</button><text v-if="sharingInfo" class="v13-copy">{{ t('先核对共享对象与项目，再确认关系。生成邀请不代表对方已接受；有效共享范围可在共享管理中调整或撤回，关闭共享不删除原始记录。') }}</text><button class="family-privacy" @tap="privacy">{{ t('了解共享与隐私 →') }}</button></view>
    <view v-if="!user.token" class="state-card center"><text class="state-title">{{ t('登录后查看亲友关怀') }}</text><text class="state-desc">{{ t('共享关系按账号与授权范围核对，登录不会自动接受邀请。') }}</text><button class="minor-button" @tap="login">{{ t('登录后继续') }}</button></view>
    <view v-else-if="loading && !members.length" class="state-card"><view class="skeleton wide"/><view class="skeleton"/><view class="skeleton short"/></view>
    <view v-else-if="loadFailed" class="state-card center"><text class="state-title">{{ t('加载失败') }}</text><text class="state-desc">{{ t('请检查网络后重试') }}</text><button class="minor-button" @tap="loadPage">{{ t('重新加载') }}</button></view>
    <template v-else>
      <view v-if="!isV13||manageOpen||inviteCode||invitePreview" class="card accept-card">
        <text class="card-title">{{ t('接受亲友邀请') }}</text>
        <text class="card-desc">{{ t('通过邀请码或扫码接受定向分享，确认后建立共享关系') }}</text>
        <view class="invite-code-row">
          <input
            v-model="inviteCode"
            class="invite-code-input"
            maxlength="16"
            :placeholder="t('输入邀请码')"
            confirm-type="done"
            @input="invitePreview = null; inviteError = ''"
            @confirm="loadInvitePreview()"
          />
          <button class="accept-button" :disabled="acceptDisabled" :loading="inviteSubmitting" @tap="confirmAcceptInvite()">
              {{ invitePreview?.inviteCode === normalizedInviteCode ? t('确认接受邀请') : t('查看邀请范围') }}
          </button>
        </view>
        <view v-if="invitePreview" class="invite-preview">
          <text class="preview-title">{{ t('{name} 邀请你共享健康数据', { name: invitePreview.inviterName }) }}</text>
          <text class="preview-desc">{{ invitePreview.permissionSummary }}</text>
        </view>
        <text v-if="inviteError" class="invite-error">{{ inviteError }}</text>
        <button class="scan-button" :disabled="inviteLoading || inviteSubmitting" @tap="scanInviteCode">
          {{ inviteLoading ? t('正在确认邀请') : t('扫码接受邀请') }}
        </button>
      </view>
      <view v-if="pendingInvites.length" class="card pending-card">
        <text class="card-title">{{ t('待处理邀请') }}</text>
        <view v-for="invite in pendingInvites" :key="invite.id || invite.inviteCode" class="pending-item">
          <view class="pending-avatar">{{ (invite.inviterName || t('亲')).slice(0, 1) }}</view>
          <view class="grow">
            <text class="pending-name">{{ invite.inviterName || t('亲友邀请') }}</text>
            <text class="card-desc">{{ t('邀请你查看共享的健康数据') }}</text>
          </view>
          <button class="pending-accept" @tap="acceptPendingInvite(invite)">{{ t('查看') }}</button>
        </view>
      </view>

      <view v-if="!isV13||members.length" class="section-head"><text class="section-title">{{ t('我的亲友') }}</text></view>
      <view v-if="members.length" class="member-tabs">
        <view v-for="item in members" :key="item.id" class="member-pill" :class="{ active: String(item.id) === String(selectedId) }" @tap="selectMember(item)">
          <view class="avatar">{{ (item.name || item.nickname || t('亲')).slice(0, 1) }}</view><text>{{ item.name || item.nickname || t('亲友') }}</text>
        </view>
      </view>

      <view v-if="selectedMember" class="card health-card">
        <view class="health-head">
          <view class="health-title">
            <text class="card-title">{{ t('{name}的健康摘要', { name: selectedMember.name || selectedMember.nickname || t('亲友') }) }}</text>
            <text class="card-desc">{{ summary.lastSync }}</text>
          </view>
          <view class="health-actions">
            <text v-if="readablePermission(selectedMember)" class="detail-anchor" @tap.stop="goCareDetail">{{ t('查看明细 ›') }}</text>
            <text class="edit-remark" @tap.stop="editMemberRemark">{{ t('修改备注') }}</text>
            <view class="status" :class="{ online: summary.connected }">{{ summary.connectionText }}</view>
          </view>
        </view>
        <view v-if="!readablePermission(selectedMember)" class="permission-empty"><text class="empty-icon">♡</text><text class="empty-title">{{ t('对方暂未开放健康数据') }}</text><text class="empty-desc">{{ t('授权后，健康摘要会显示在这里') }}</text></view>
        <view v-else-if="dashboardLoading" class="metric-grid"><view v-for="i in 6" :key="i" class="metric skeleton-box"/></view>
        <view v-else-if="dashboardFailed" class="permission-empty"><text class="empty-title">{{ t('本次摘要读取失败') }}</text><button class="minor-button" @tap="loadDashboard(selectedMember)">{{ t('重新读取该亲友摘要') }}</button></view>
        <view v-else class="metric-grid">
          <view class="metric"><text class="metric-label">{{ t('睡眠') }}</text><text class="metric-value">{{ summary.sleep }}</text></view>
          <view class="metric"><text class="metric-label">{{ t('平均心率') }}</text><text class="metric-value">{{ formatMetric(summary.heartRate, t('次/分')) }}</text></view>
          <view class="metric"><text class="metric-label">{{ t('平均血氧') }}</text><text class="metric-value">{{ formatMetric(summary.spo2, '%') }}</text></view>
          <view class="metric"><text class="metric-label">{{ t('今日步数') }}</text><text class="metric-value">{{ formatMetric(summary.steps, t('步')) }}</text></view>
          <view class="metric metric-wide"><text class="metric-label">{{ t('自述感受') }}</text><text class="metric-value blue">{{ summary.emotion }}</text></view>
        </view>
      </view>
      <view v-else-if="!isV13" class="card empty-friends"><view class="empty-orbit">♡</view><text class="empty-title">{{ t('还没有共享数据的亲友') }}</text><text class="empty-desc">{{ t('可在上方输入邀请码或扫描小程序码接受邀请') }}</text></view>

      <button v-if="isV13" class="family-info" :aria-expanded="manageOpen" @tap="manageOpen=!manageOpen">{{manageOpen?t('收起邀请与共享管理'):t('邀请与共享管理')}} {{manageOpen?'⌃':'⌄'}}</button>
      <view v-if="!isV13||manageOpen" class="card share-card">
        <text class="card-title">{{ t('分享我的数据') }}</text>
        <text class="card-desc">{{ t('生成二维码和链接，邀请亲友查看我的健康摘要') }}</text>
        <button class="share-button" @tap="goShare">{{ t('分享我的数据') }}</button>
      </view>
    </template>
  </view>
</template>

<style lang="scss" scoped>
.page{min-height:100vh;box-sizing:border-box;padding:0 28rpx 80rpx;background:linear-gradient(180deg,#dfeaff 0,#eef4f3 360rpx,#f1f3f6 720rpx)}.nav{min-height:176rpx;padding-top:calc(70rpx + var(--status-bar-height, 0px));box-sizing:border-box;display:flex;align-items:center;justify-content:space-between}.back,.nav-space{width:72rpx}.back{font-size:66rpx;line-height:1;color:#202938}.nav-title{font-size:36rpx;font-weight:800;color:#172033}.card,.state-card{margin-top:24rpx;padding:34rpx;border-radius:46rpx;background:#fff;box-shadow:0 14rpx 40rpx rgba(35,72,132,.06)}.grow{flex:1;min-width:0}.card-title{display:block;font-size:36rpx;font-weight:800;color:#111b2c}.card-desc{display:block;margin-top:8rpx;font-size:25rpx;line-height:1.45;color:#8b94a3}.invite-code-row{display:flex;align-items:center;margin-top:24rpx;padding:8rpx 10rpx 8rpx 28rpx;border-radius:28rpx;background:#f1f5fd}.invite-code-input{flex:1;height:72rpx;font-size:27rpx;color:#1f2937}.accept-button{width:128rpx;height:72rpx;margin:0;border:0;border-radius:26rpx;background:#2e70fc;color:#fff;font-size:28rpx;font-weight:700;line-height:72rpx;box-shadow:0 8rpx 22rpx rgba(46,112,252,.25)}.accept-button[disabled]{background:#b9c8e8;color:#f5f7fb;box-shadow:none}.accept-button::after,.scan-button::after,.pending-accept::after,.share-button::after{border:0}.scan-button{height:84rpx;margin:18rpx 0 0;border:0;border-radius:28rpx;background:#eff4ff;color:#286af1;font-size:27rpx;line-height:84rpx}.invite-preview{margin-top:18rpx;padding:20rpx 24rpx;border-radius:22rpx;background:#f7f9fc}.preview-title,.preview-desc{display:block}.preview-title{font-size:27rpx;font-weight:700;color:#293448}.preview-desc{margin-top:7rpx;font-size:24rpx;color:#818b9b}.invite-error{display:block;margin-top:14rpx;font-size:24rpx;color:#d95050}.pending-card{padding-bottom:20rpx}.pending-item{display:flex;align-items:center;padding:22rpx 0;border-bottom:1rpx solid #edf0f5}.pending-item:last-child{border-bottom:0}.pending-avatar{display:flex;align-items:center;justify-content:center;width:68rpx;height:68rpx;margin-right:18rpx;border-radius:50%;background:#eaf1ff;color:#2e70fc;font-size:28rpx;font-weight:700}.pending-name{display:block;font-size:29rpx;font-weight:700;color:#253044}.pending-accept{width:108rpx;height:64rpx;margin:0;border:0;border-radius:24rpx;background:#eff4ff;color:#2e70fc;font-size:25rpx;line-height:64rpx}.section-head{display:flex;align-items:flex-end;justify-content:space-between;margin:42rpx 8rpx 20rpx}.section-title{font-size:36rpx;font-weight:800;color:#172033}.member-tabs{display:flex;gap:16rpx;overflow-x:auto;padding-bottom:4rpx}.member-pill{flex:none;display:flex;align-items:center;padding:10rpx 24rpx 10rpx 10rpx;border:2rpx solid transparent;border-radius:999rpx;background:#fff;color:#697383;font-size:27rpx}.member-pill.active{border-color:#2e70fc;background:#edf3ff;color:#1f64ef;font-weight:700}.avatar{display:flex;align-items:center;justify-content:center;width:58rpx;height:58rpx;margin-right:12rpx;border-radius:50%;background:#e8eef9;color:#5573a6}.member-pill.active .avatar{background:#2e70fc;color:#fff}.health-head{display:flex;align-items:flex-start;justify-content:space-between;gap:18rpx}.health-title{flex:1;min-width:0}.health-actions{display:flex;flex:none;flex-direction:column;align-items:flex-end;gap:10rpx}.edit-remark{padding:4rpx 2rpx;font-size:25rpx;line-height:1.4;color:#2e70fc}.status{padding:9rpx 17rpx;border-radius:999rpx;background:#f1f3f7;color:#8992a0;font-size:22rpx}.status.online{background:#e8f8ef;color:#27a865}.metric-grid{display:grid;grid-template-columns:1fr 1fr;gap:18rpx;margin-top:30rpx}.metric{box-sizing:border-box;min-height:124rpx;padding:24rpx;border-radius:22rpx;background:#f6f8fb}.metric-wide{grid-column:1/3}.metric-label,.metric-value{display:block}.metric-label{font-size:24rpx;color:#8b94a2}.metric-value{margin-top:12rpx;font-size:31rpx;font-weight:800;color:#1c2534}.metric-value.blue{color:#2e70fc}.permission-empty,.empty-friends,.center{display:flex;flex-direction:column;align-items:center;text-align:center}.permission-empty{margin-top:28rpx;padding:38rpx;border-radius:22rpx;background:#f7f9fc}.empty-icon{font-size:58rpx;color:#79a3ff}.empty-title,.state-title{margin-top:12rpx;font-size:30rpx;font-weight:800;color:#273142}.empty-desc,.state-desc{margin-top:10rpx;font-size:25rpx;color:#939ba8}.empty-orbit{display:flex;align-items:center;justify-content:center;width:106rpx;height:106rpx;border-radius:50%;background:#edf3ff;color:#2e70fc;font-size:48rpx}.share-card{margin-top:34rpx}.share-button{height:94rpx;margin:25rpx 0 0;border:0;border-radius:47rpx;background:#2e70fc;color:#fff;font-size:30rpx;font-weight:700;line-height:94rpx}.minor-button{height:72rpx;margin-top:25rpx;padding:0 38rpx;border:0;border-radius:999rpx;background:#2e70fc;color:#fff;font-size:26rpx;line-height:72rpx}.minor-button::after{border:0}.skeleton{height:26rpx;margin:18rpx 0;border-radius:12rpx;background:#eef1f6}.skeleton.wide{width:76%}.skeleton.short{width:42%}.skeleton-box{animation:pulse 1.2s infinite;background:#eef1f6}@keyframes pulse{50%{opacity:.55}}
.detail-anchor{padding:4rpx 2rpx;font-size:25rpx;font-weight:800;line-height:1.4;color:#2e70fc}
</style>

<style scoped>.family-intro{padding:20rpx 8rpx}.family-info{background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);min-height:44px;line-height:1.7;text-align:left;margin:24rpx 0}.family-info::after{border:0}</style>

<style scoped>
.v13-family .v13-heading{font-weight:400}.v13-family .family-intro{padding:36rpx 8rpx 0}
.v13-family .family-scope-status{margin-top:36rpx;padding:34rpx 28rpx;border-radius:32rpx;background:rgba(255,255,255,.78);color:#163348;font-size:var(--v2-body-size,30rpx);line-height:1.8}
.v13-family .family-info{padding:12rpx 0;color:#225b83}
.v13-family .family-privacy{margin:40rpx 0 12rpx;padding:24rpx;border-radius:26rpx;background:#d5e7f3;color:#163348;font-size:var(--v2-body-size,30rpx);line-height:1.6;min-height:44px;font-weight:400;white-space:normal;height:auto}
.v13-family .family-privacy::after{border:0}
.v13-family .card,.v13-family .state-card{box-shadow:none;background:rgba(255,255,255,.78);border-radius:32rpx}
.v13-family .card-title,.v13-family .section-title{font-size:var(--v2-heading-size,36rpx);color:#163348}
.v13-family .card-desc,.v13-family .preview-desc,.v13-family .metric-label,.v13-family .empty-desc{font-size:var(--v2-small-size,26rpx);color:#526b7c;line-height:1.7}
.v13-family .accept-button{width:auto;max-width:48%;height:auto;min-height:44px;flex-shrink:0;padding:16rpx 22rpx;font-size:var(--v2-small-size,26rpx);line-height:1.5;box-shadow:none;background:#d5e7f3;color:#163348;white-space:normal}
.v13-family .invite-code-input{min-width:0;font-size:var(--v2-body-size,30rpx)}
.v13-family .health-head{flex-wrap:wrap}
.v13-family .health-actions{flex-shrink:1;max-width:100%;align-items:flex-start}
.v13-family .metric-value,.v13-family .preview-title,.v13-family .empty-title{font-size:var(--v2-body-size,30rpx);color:#163348;line-height:1.6;overflow-wrap:anywhere}
.v13-family .metric-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
.v13-family .metric{min-width:0;background:#edf5f8}
.v13-family .scan-button,.v13-family .share-button{height:auto;min-height:44px;padding:20rpx;font-size:var(--v2-body-size,30rpx);line-height:1.6;background:#d5e7f3;color:#163348;box-shadow:none}
</style>
