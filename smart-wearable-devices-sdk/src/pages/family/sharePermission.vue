<script setup lang="ts">
import '@/pages/family/i18n/pack';
import { useI18n } from '@/i18n';
import {validFamilyRows} from './familyContract';
import { useAppearancePage } from '@/appearance/useAppearance';
import V13Header from '@/appearance/V13Header.vue';
import { ref, computed, watch } from 'vue';
import { onLoad, onUnload } from '@dcloudio/uni-app';
import { useUserStore } from '@/stores/user';
import { getFamilyMemberDetail, updateFamilyPermissions, updateFamilyRelation, type FamilyMember } from '@/common/api/family';
const { t } = useI18n();
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
const user = useUserStore();
const owner = () => JSON.stringify([user.userInfo?.id, user.token]);
const memberId = ref(0), relationId = ref(0), member = ref<FamilyMember | null>(null);
const saving = ref(false), loading = ref(false), ready = ref(false), uncertain = ref(false), message = ref('');
const emptyPermissions = () => ({ vitalSigns:false, sleep:false, motion:false, alerts:false, aiSummary:false, deviceStatus:false });
const permissions = ref<Record<string, boolean>>(emptyPermissions());
const items = computed(() => [
 {key:'vitalSigns', title:t('生命体征'), desc:t('心率、血氧、皮肤温度、压力等已有指标')},
 {key:'sleep', title:t('睡眠数据'), desc:t('已有睡眠评分、时长与睡眠记录')},
 {key:'motion', title:t('活动数据'), desc:t('步数、活动时间和活动记录')},
 {key:'alerts', title:t('提醒记录'), desc:t('已有服务端提示记录；不代表订阅新通知')},
 {key:'aiSummary', title:t('AI 摘要'), desc:t('已有摘要；不代表授权生成新的解释')},
 {key:'deviceStatus', title:t('设备状态'), desc:t('绑定、连接、同步时间和电量')}
]);
let revision = 0;
async function loadDetail() {
 const id=++revision, session=owner();
 ready.value=false; member.value=null; permissions.value=emptyPermissions(); message.value=''; loading.value=true;
 try {
  if(!user.token||!Number.isSafeInteger(memberId.value)||memberId.value<=0||!Number.isSafeInteger(relationId.value)||relationId.value<0)throw Error(t('请从已登录账号的亲友档案重新进入'));
  const detail=await getFamilyMemberDetail({memberId:memberId.value});
  if(id!==revision||session!==owner())return;
  if(!validFamilyRows([detail],'members')||String(detail.id)!==String(memberId.value)||!detail?.permissions||typeof detail.permissions!=='object'||Array.isArray(detail.permissions))throw Error(t('共享对象或权限范围尚未核对一致，暂不能修改'));
  if(relationId.value&&relationId.value!==Number(detail.relationId))throw Error(t('共享对象已变化，请重新进入'));
  member.value=detail;
  permissions.value=Object.fromEntries(items.value.map(item=>[item.key,detail.permissions?.[item.key]===true]));
  ready.value=true; uncertain.value=false;
 } catch(error) { if(id===revision)message.value=error instanceof Error?error.message:t('共享范围读取失败，请重试'); }
 finally { if(id===revision)loading.value=false; }
}
const toggle=(key:string)=>{if(ready.value&&!saving.value&&!uncertain.value)permissions.value[key]=!permissions.value[key];};
const setPermission=(key:string,event:any)=>{if(ready.value&&!saving.value&&!uncertain.value)permissions.value[key]=event?.detail?.value===true;};
async function save(){
 if(!ready.value||saving.value||uncertain.value)return;
 const snapshot={...permissions.value},session=owner(),id=revision;
 saving.value=true;
 const selected=items.value.filter(item=>snapshot[item.key]).map(item=>item.title).join('、')||t('不共享任何项目');
 const confirmed=await new Promise<boolean>(resolve=>uni.showModal({title:t('确认共享范围'),content:t('对象：{name}。允许查看：{scope}。关系持续期间生效，可在共享管理中撤回。', { name: member.value?.name || t('当前亲友'), scope: selected }),confirmText:t('确认保存'),success:r=>resolve(r.confirm===true),fail:()=>resolve(false)}));
 if(!confirmed||id!==revision||session!==owner()){if(id===revision)saving.value=false;return;}
 try{
  // The relation endpoint already updates its member permissions atomically.
  // Do not issue a second independent permission write after it succeeds.
  if(relationId.value)await updateFamilyRelation(relationId.value,{permissionScope:snapshot});
  else await updateFamilyPermissions({memberId:memberId.value,permissions:snapshot});
  if(id!==revision||session!==owner())return;
  message.value=t('共享范围已保存');
 }catch{
  if(id===revision){uncertain.value=true;message.value=t('保存结果尚未确认，请重新读取实际范围后再修改');}
 }finally{if(id===revision)saving.value=false;}
}
watch(owner,()=>{revision++;ready.value=false;member.value=null;permissions.value=emptyPermissions();saving.value=false;loading.value=false;uncertain.value=false;message.value=t('账号已切换，请返回当前账号的亲友档案重新进入');},{flush:'sync'});
onUnload(()=>{revision++;});
onLoad((q:any)=>{memberId.value=Number(q?.memberId||0);relationId.value=Number(q?.relationId||0);void loadDetail();});
</script>

<template>
  <view class="page" :class="[{ 'v13-page v13-subpage v13-family': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <V13Header v-if="isV13" :title="t('共享权限')" back />
    <uv-navbar v-else placeholder :title="t('共享权限')" bgColor="#f1f3f6"></uv-navbar>

    <view class="header">
      <view class="title">{{ t('{name}的数据共享', { name: member?.name || t('当前亲友') }) }}</view>
      <view class="desc">{{ t('先核对共享对象和已有范围，确认后再保存。关闭不会删除原始记录，完整撤回请到共享管理。') }}</view><view v-if="loading || message" class="desc" role="status">{{ loading ? t('正在读取实际共享范围…') : message }}</view><button v-if="!ready || uncertain" :disabled="loading || saving" @tap="loadDetail">{{ t('重新读取共享范围') }}</button>
      <view class="auth-note">{{ t('父母本人认领档案后，子女端仅可查看已有授权范围，不能继续调整。') }}</view>
    </view>

    <view class="list">
      <view v-for="item in items" :key="item.key" class="permission-item" @click="toggle(item.key)">
        <view>
          <view class="item-title">{{ item.title }}</view>
          <view class="item-desc">{{ item.desc }}</view>
        </view>
        <switch :disabled="!ready || saving || uncertain" :checked="permissions[item.key]" :color="isV13 ? '#2459B8' : '#2E70FC'" @click.stop @change.stop="setPermission(item.key, $event)" />
      </view>
    </view>

    <view class="bottom-action">
      <uv-button :disabled="!ready || saving || uncertain" :loading="saving" :text="t('核对并保存权限')" :color="isV13 ? '#2459B8' : '#2E70FC'" :customStyle="{ height: '96rpx' }" :customTextStyle="{ fontSize: '34rpx' }" @click="save" />
    </view>
  </view>
</template>

<style lang="scss" scoped>
.page {
  min-height: 100vh;
  background: #f1f3f6;
  padding: 0 30rpx 140rpx;
  box-sizing: border-box;
}
.header,
.list {
  margin-top: 28rpx;
  padding: 34rpx;
  background: #ffffff;
  border-radius: 24rpx;
}
.title {
  font-size: 40rpx;
  font-weight: 800;
  color: #111827;
}
.desc {
  margin-top: 14rpx;
  color: #6b7280;
  font-size: 28rpx;
  line-height: 1.7;
}
.auth-note {
  margin-top: 18rpx;
  padding: 18rpx 22rpx;
  border-radius: 18rpx;
  background: #fff7ed;
  color: #9a3412;
  font-size: 26rpx;
  line-height: 1.6;
}
.permission-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 28rpx 0;
  border-bottom: 1rpx solid #eef2f7;
}
.permission-item:last-child {
  border-bottom: 0;
}
.item-title {
  font-size: 32rpx;
  font-weight: 700;
  color: #111827;
}
.item-desc {
  margin-top: 8rpx;
  width: 500rpx;
  color: #6b7280;
  font-size: 26rpx;
  line-height: 1.5;
}
.bottom-action {
  position: fixed;
  left: 30rpx;
  right: 30rpx;
  bottom: 40rpx;
}
</style>
