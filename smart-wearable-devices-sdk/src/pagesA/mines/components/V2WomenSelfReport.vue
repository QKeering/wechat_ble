<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { ref, watch, onMounted } from 'vue';
import { useI18n } from '@/i18n';
import { onShow, onHide } from '@dcloudio/uni-app';
import { useUserStore } from '@/stores/user';
import { WOMEN_CONCERNS, womenPreferenceKey, parseWomenPreference, persistWomenPreference } from './womenPreference';
const { t, tt } = useI18n();
const emit=defineEmits<{(event:'close'):void}>();
const user=useUserStore(),enabled=ref(false),note=ref(''),labels=ref<string[]>([]),version=ref(0),ready=ref(false),message=ref('');
const detailsOpen=ref(false);
let loadedOwner='';
const owner=()=>user.token&&user.userInfo?.id!=null?JSON.stringify([user.userInfo.id,user.token]):'';
const key=()=>womenPreferenceKey(user.userInfo?.id);
function read(){
 ready.value=false;enabled.value=false;note.value='';labels.value=[];version.value=0;message.value='';loadedOwner=owner();
 if(!loadedOwner){message.value=t('登录后可保留自己的选择');return;}
 try{
  const saved=parseWomenPreference(uni.getStorageSync(key()));
  const draft=parseWomenPreference(uni.getStorageSync(key()+':draft'));
  const value=draft||saved;
  if(value){enabled.value=value.enabled;note.value=value.note;labels.value=value.labels||[];version.value=value.version;}
  if(draft&&(!saved||draft.version!==saved.version||draft.enabled!==saved.enabled||draft.note!==saved.note||JSON.stringify(draft.labels)!==JSON.stringify(saved.labels)))message.value=t('已恢复本机草稿，尚未确认保存');
  ready.value=true;
 }catch(e){message.value=e instanceof Error?e.message:t('读取失败，请重试');}
}
function draft(){
 if(!ready.value||!loadedOwner||loadedOwner!==owner())return false;
 try{const value={enabled:enabled.value,note:note.value,labels:labels.value,version:version.value};uni.setStorageSync(key()+':draft',value);if(JSON.stringify(parseWomenPreference(uni.getStorageSync(key()+':draft')))!==JSON.stringify(parseWomenPreference(value)))throw Error();message.value='';return true;}
 catch{message.value=t('草稿未能保留，当前输入仍在，请重试后再离开');return false;}
}
function changeEnabled(event:any){enabled.value=Array.isArray(event.detail?.value)&&event.detail.value.includes('enabled');draft();}
function toggle(label:string){labels.value=labels.value.includes(label)?labels.value.filter(v=>v!==label):[...labels.value,label];draft();}
function save(){
 if(!ready.value||loadedOwner!==owner())return;
 try{
  const next=persistWomenPreference(uni,key(),{enabled:enabled.value,note:note.value,labels:labels.value,version:version.value});
  version.value=next.version;note.value=next.note;
  // Keep the draft at the same version even if storage removal fails.
  const retained=draft();
  message.value=retained?t('已保存到本机当前账号，未开启AI使用或共享'):t('选择已保存，但草稿保留未确认；当前输入仍在，请重新读取后核对');
 }catch(e){message.value=e instanceof Error?e.message:t('保存失败，输入仍保留');}
}
function handleBack(){return ready.value&&!draft();}
defineExpose({handleBack});
function skip(){if(!ready.value||draft())emit('close');}
watch(()=>JSON.stringify([user.userInfo?.id,user.token]),read,{flush:'sync'});
onShow(()=>{if(!ready.value||loadedOwner!==owner())read();});
onHide(draft);
onMounted(()=>{if(!ready.value)read();});
const legacy=()=>uni.navigateTo({url:'/homeDetail/periodQuestionnaire/periodQuestionnaire'});
async function reloadSaved(){
 const requestOwner=owner(),requestKey=key();
 const result=await uni.showModal({title:t('重新读取已保存选择'),content:t('当前草稿将被已保存的选择替换，是否继续？')});
 if(!result.confirm||requestOwner!==owner())return;
 try{
  const saved=parseWomenPreference(uni.getStorageSync(requestKey));
  uni.removeStorageSync(requestKey+':draft');
  enabled.value=saved?.enabled||false;note.value=saved?.note||'';labels.value=saved?.labels||[];version.value=saved?.version||0;
  loadedOwner=requestOwner;ready.value=true;message.value=t('已重新读取本机保存的选择');
 }catch{message.value=t('重新读取失败，当前输入仍保留');}
}
</script>
<template><view>
<text class="copy">{{ t('自愿填写 · 可随时修改') }}</text><text class="heading">{{ t('关于自己的阶段，') }}<br/>{{ t('你最有发言权。') }}</text><text class="copy">{{ t('不根据年龄或一晚信号自动判断。') }}</text>
<checkbox-group @change="changeEnabled"><label class="row opt-in"><checkbox value="enabled" :checked="enabled" :disabled="!ready" color="#225b83"/><text>{{ t('我想开启女性健康记录') }}</text></label></checkbox-group>

<label class="copy" for="women-note">{{ t('阶段、关注或感受（可选）') }}</label><textarea id="women-note" v-model="note" :disabled="!ready" maxlength="1000" @input="draft" :placeholder="t('愿意时再写，不必选择固定阶段')"/>
<text v-if="message" class="copy" role="status">{{ tt(message) }}</text><button class="primary" :disabled="!ready" @tap="save">{{ t('保存我的选择') }}</button><button @tap="skip">{{ t('先跳过') }}</button><button v-if="!ready" @tap="read">{{ t('重新读取记录') }}</button>
<button class="row" :aria-expanded="detailsOpen" @tap="detailsOpen=!detailsOpen"><text>{{ t('关注标签与记录管理') }}</text><uv-icon :name="detailsOpen?'arrow-up':'arrow-down'" size="16" color="#526b7c"/></button>
<view v-if="detailsOpen"><text class="copy">{{ t('我的关注（可选）') }}</text><view class="tags"><button v-for="label in WOMEN_CONCERNS" :key="label" :disabled="!ready" :aria-pressed="labels.includes(label)" :class="{selected:labels.includes(label)}" @tap="toggle(label)">{{ tt(label) }}</button></view><button v-if="ready" @tap="reloadSaved">{{ t('重新读取已保存选择') }}</button>
<text class="copy">{{ t('选择与草稿仅保存在本机当前账号。保存不代表同意AI使用或对外共享；关闭记录不删除已有周期日期。') }}</text>
<button @tap="legacy">{{ t('原有周期设置 ›') }}</button><text v-if="version" class="copy">{{ t('本机已保存第{version}版', { version }) }}</text></view>
</view></template>
<style scoped>
.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:32rpx 0}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:24rpx 0}.row{display:flex;align-items:center;justify-content:space-between;gap:24rpx;min-height:52px;font-size:var(--v2-body-size,32rpx)}.row text{flex:1}button{background:transparent;color:#225b83;text-align:left;min-height:44px;font-size:var(--v2-body-size,32rpx);line-height:1.6;margin:24rpx 0}button::after{border:0}.primary{background:#d5e7f3;border-radius:26rpx;padding:26rpx;text-align:center}.tags{display:flex;gap:12rpx;flex-wrap:wrap}.tags button{margin:0;padding:16rpx;background:#e7f1f6;border-radius:18rpx}.tags .selected{background:#225b83;color:white}textarea{box-sizing:border-box;width:100%;min-height:220rpx;padding:24rpx;background:white;border-radius:20rpx;font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#163348}
.opt-in{justify-content:flex-start;gap:18rpx;margin:32rpx 0 48rpx}.opt-in checkbox{flex-shrink:0}</style>
