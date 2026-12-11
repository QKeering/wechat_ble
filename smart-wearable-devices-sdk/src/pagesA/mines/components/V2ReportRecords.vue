<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref,reactive,watch,onMounted,onUnmounted} from 'vue';
import { useI18n } from '@/i18n';
import {onShow} from '@dcloudio/uni-app';
import {useUserStore} from '@/stores/user';
import {reportRequest} from './reportRequest';
import {sourceValue,sourceTime} from './reportSource';
import {readReportDraft,keepReportDraft} from './reportDraft';
import V2DetectionGuide from './V2DetectionGuide.vue';
import V2ReportHistory from './V2ReportHistory.vue';
import V2XiaoqingManage from './V2XiaoqingManage.vue';
import V2ReportSourceDetails from './V2ReportSourceDetails.vue';
const { t } = useI18n();
const guide=ref<{handleBack:()=>boolean}|null>(null);
const emit=defineEmits<{(event:'title',title:string):void}>();
const user=useUserStore(),stage=ref<'list'|'edit'|'preview'|'detail'|'limits'|'carry'|'guide'|'history'>('list'),items=ref<any[]>([]),selected=ref<any>(null),busy=ref(false),ready=ref(false),message=ref(''),pending=ref<Record<string,unknown>|null>(null),confirmWithdraw=ref(false);
watch(stage,value=>emit('title',t(({list:'检测记录',edit:'核对报告来源',preview:'确认报告信息',detail:'本次报告资料',limits:'报告说明',carry:'带报告问小轻',guide:'检测说明与适用范围',history:'检测历史与趋势'})[value])),{immediate:true});
const fields=[{key:'projectName',label:'项目名称',max:160},{key:'sampleType',label:'样本类型',max:120},{key:'sampledAt',label:'采样时间（含时区）',max:40},{key:'assessor',label:'检测机构或评估方',max:160},{key:'method',label:'检测方法',max:160},{key:'methodVersion',label:'方法版本',max:80},{key:'result',label:'原始结果',max:2000},{key:'unit',label:'原始单位',max:80},{key:'referenceSource',label:'参考范围及来源',max:1000},{key:'sourceName',label:'报告来源',max:160},{key:'qualityNote',label:'补充说明（可选）',max:1000}];
const form=reactive<Record<string,string>>(Object.fromEntries(fields.map(f=>[f.key,''])));
const historyFilter=ref({project:'',from:'',to:''}),detailOrigin=ref<'list'|'history'>('list');
const nextCursor=ref(''),hasMore=ref(false),paginationKnown=ref(false),total=ref<number|null>(null);
let generation=0;const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
const restored=readReportDraft(owner());if(restored){Object.assign(form,restored.form);pending.value=restored.pending;stage.value=restored.stage;selected.value=restored.selected;if(restored.historyFilter)historyFilter.value=restored.historyFilter;if(restored.detailOrigin)detailOrigin.value=restored.detailOrigin;}
async function fetchPage(more:boolean){
 if(busy.value||(more&&(!hasMore.value||!nextCursor.value)))return;
 const id=++generation,session=owner();busy.value=true;if(!more){ready.value=false;paginationKnown.value=false;}message.value='';
 try{
  const data=await reportRequest(more?'?cursor='+encodeURIComponent(nextCursor.value):'');
  if(id!==generation||session!==owner())return;
  if(!Array.isArray(data?.items))throw Error(t('未获得明确报告列表'));
  if(data.hasMore===true&&(typeof data.nextCursor!=='string'||!data.nextCursor.trim()||(more&&data.nextCursor===nextCursor.value)))throw Error(t('报告分页状态不完整，请重新读取；已读记录保留。'));
  const current=new Map(items.value.map(r=>[r.id,r]));const incoming=data.items.map((r:any)=>{const old=current.get(r.id);return old&&old.version>=r.version?old:r;});
  if(more){incoming.forEach((r:any)=>current.set(r.id,r));items.value=[...current.values()];}else items.value=incoming;
  paginationKnown.value=typeof data.hasMore==='boolean';hasMore.value=data.hasMore===true&&typeof data.nextCursor==='string'&&!!data.nextCursor;nextCursor.value=hasMore.value?data.nextCursor:'';total.value=Number.isInteger(data.total)&&data.total>=0?data.total:null;ready.value=true;
 }catch(e){if(id===generation)message.value=e instanceof Error?e.message:t('报告读取失败');}
 finally{if(id===generation)busy.value=false;}
}
async function load(){await fetchPage(false);}
async function loadMore(){await fetchPage(true);}
function preview(){
 if(busy.value||pending.value)return;
 if(fields.some(f=>f.key!=='qualityNote'&&!form[f.key].trim())){message.value=t('请按原报告补齐来源、结果、单位和方法；未知时不要猜填。');return;}
 const match=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?([+-])(\d{2}):(\d{2})$/.exec(form.sampledAt.trim());
 if(!match){message.value=t('采样时间请填写为 年-月-日T时:分:秒+时区，例如 2026-11-01T08:00:00+08:00');return;}
 const [year,month,day,hour,minute,second,offsetHour,offsetMinute]=[1,2,3,4,5,6,8,9].map(i=>Number(match[i]||0)),calendar=new Date(Date.UTC(year,month-1,day));
 const at=new Date(form.sampledAt.trim());
 if(calendar.getUTCFullYear()!==year||calendar.getUTCMonth()!==month-1||calendar.getUTCDate()!==day||hour>23||minute>59||second>59||offsetHour>14||offsetMinute>59||(offsetHour===14&&offsetMinute!==0)||!Number.isFinite(at.getTime())||at.getTime()>Date.now()){message.value=t('请核对真实采样日期、时间和时区，不可填写未来时间');return;}
 message.value='';stage.value='preview';
}
async function save(){
 if(busy.value||stage.value!=='preview')return;
 if(!pending.value)pending.value={projectId:'user-declared-report',...Object.fromEntries(fields.map(f=>[f.key,form[f.key].trim()])),timezone:form.sampledAt.trim().slice(-6),operationKey:'report-'+Date.now()+'-'+Math.random().toString(36).slice(2,10)};
 const id=generation,session=owner();busy.value=true;message.value='';
 try{const record=await reportRequest('',{...pending.value});if(id!==generation||session!==owner())return;selected.value=record;items.value=[record,...items.value.filter(r=>r.id!==record.id)];pending.value=null;fields.forEach(f=>form[f.key]='');stage.value='detail';message.value=t('报告资料已保存，来源仍待核验；没有开启AI使用或对外分享');}
 catch(e:any){if(id===generation){message.value=e.message||t('提交结果未确认');if([400,422].includes(e.status)){pending.value=null;stage.value='edit';}}}
 finally{if(id===generation)busy.value=false;}
}
async function withdraw(){
 if(!confirmWithdraw.value||!selected.value||busy.value)return;const id=generation,session=owner(),record=selected.value;busy.value=true;confirmWithdraw.value=false;message.value='';
 try{const next=await reportRequest('/'+record.id+'/withdraw',{version:record.version});if(id!==generation||session!==owner())return;selected.value=next;items.value=items.value.map(r=>r.id===next.id?next:r);message.value=t('该报告资料已撤回');}
 catch(e){if(id===generation)message.value=e instanceof Error?e.message:t('撤回结果未确认，请重新读取后核对');}
 finally{if(id===generation)busy.value=false;}
}
const uniRecords=()=>uni.switchTab({url:'/pages/health/health'});
const edit=()=>{stage.value=pending.value?'preview':'edit';message.value='';};
const detail=(r:any)=>{detailOrigin.value=stage.value==='history'?'history':'list';selected.value=r;confirmWithdraw.value=false;stage.value='detail';message.value='';};
watch(owner,()=>{readReportDraft(owner());generation++;busy.value=false;ready.value=false;items.value=[];nextCursor.value='';hasMore.value=false;paginationKnown.value=false;total.value=null;selected.value=null;pending.value=null;confirmWithdraw.value=false;stage.value='list';historyFilter.value={project:'',from:'',to:''};detailOrigin.value='list';fields.forEach(f=>form[f.key]='');void load();},{flush:'sync'});
onMounted(load);onShow(()=>{if(stage.value==='list')void load();});onUnmounted(()=>{keepReportDraft(owner(),{form:{...form},pending:pending.value,stage:stage.value,selected:selected.value,historyFilter:historyFilter.value,detailOrigin:detailOrigin.value});generation++;});
function handleBack(){
 if(busy.value)return true;
 if(confirmWithdraw.value){confirmWithdraw.value=false;return true;}
 if(stage.value==='list')return false;
 if(stage.value==='guide'&&guide.value?.handleBack())return true;
 if(stage.value==='limits'||stage.value==='carry')stage.value='detail';
 else if(stage.value==='detail')stage.value=detailOrigin.value;
 else if(stage.value==='preview')stage.value=pending.value?'list':'edit';
 else stage.value='list';
 return true;
}
defineExpose({handleBack});
</script>
<template><view class="reports"><text v-if="stage==='list'" class="copy">{{ t('检测记录 · 合作能力待确认') }}</text><text v-if="stage!=='guide'&&stage!=='history'&&stage!=='detail'&&stage!=='limits'&&stage!=='carry'" class="heading">{{stage==='list'?t('每次检测，'):t('先核对来源，')}}<br/>{{stage==='list'?t('都保留清楚的来处。'):t('再理解这份记录。')}}</text><text v-if="stage!=='list'&&stage!=='guide'&&stage!=='history'&&stage!=='detail'&&stage!=='limits'&&stage!=='carry'" class="copy">{{ t('整理已有报告，不需要先开通小轻。原结果和单位保留；用户录入不等于专业来源已核验。未保存输入仅在当前小程序会话内保留。') }}</text><text v-if="busy||message" class="copy" role="status">{{busy?t('正在处理报告资料…'):message}}</text>
<template v-if="stage==='list'"><view class="report-state-note"><text class="copy">{{!ready?(busy?t('正在读取账号报告记录…'):t('报告记录尚未确认，请重新读取。')):!items.length?t('尚无报告记录，可先保留已有身体记录，不必安排新检测。'):t('报告资料按项目、样本、来源与采样时间分别保留，来源待核验。')}}</text></view><button class="primary" :disabled="busy" @tap="stage='guide'">{{ t('了解检测流程 →') }}</button><button class="row" @tap="stage='history'"><text>{{ t('历史记录与可比趋势') }}</text><text class="report-meta">{{ready?t('{count}份已读资料',{count:items.length}):t('待核对')}} ›</text></button><text class="copy">{{ t('不由试纸照片直接计算生物年龄。') }}</text><button :class="pending?'primary':'row'" :disabled="busy" @tap="edit">{{pending?t('继续核对本次提交'):t('整理一份已有报告')}} →</button><text v-if="!ready&&items.length" class="copy">{{ t('下方保留上次读取的报告，当前完整列表尚未确认。') }}</text><button v-for="record in items" :key="record.id" class="row" :disabled="busy" @tap="detail(record)"><view class="report-summary"><text>{{sourceValue(record.declared?.projectName)}}</text><text class="report-meta">{{ t('样本：{sample} · 来源：{source}', { sample: sourceValue(record.declared?.sampleType), source: sourceValue(record.declared?.sourceName) }) }}</text><text class="report-meta">{{sourceTime(record)}}</text></view><text>{{record.withdrawn?t('已撤回'):t('来源待核验')}} ›</text></button><text class="copy">{{ t('已读取{count}份{total}。{pagination}', { count: items.length, total: total!==null?t(' / 当前共{total}份',{total}):'', pagination: paginationKnown?(hasMore?t('还有更早资料可加载'):t('本次列表已读完')):t('分页状态未确认，请核对接口版本') }) }}</text><button v-if="hasMore" :disabled="busy" @tap="loadMore">{{ t('加载更多报告') }}</button><button :disabled="busy" @tap="load">{{ t('重新读取账号报告') }}</button><text class="copy">{{ t('合作方新检测项目尚未配置，本页不发起检测、付款或预约。') }}</text></template>
<template v-else-if="stage==='history'"><V2ReportHistory :items="items" :ready="ready" :filter="historyFilter" :busy="busy" :has-more="hasMore" :pagination-known="paginationKnown" :total="total" @more="loadMore" @filter="historyFilter=$event" @detail="detail" @back="stage='list'"/></template><template v-else-if="stage==='guide'"><V2DetectionGuide ref="guide" @title="emit('title',$event)" @back="stage='list'" @records="uniRecords"/></template><template v-else-if="stage==='edit'"><view v-for="field in fields" :key="field.key"><label class="copy" :for="'report-'+field.key">{{ t(field.label) }}</label><textarea :id="'report-'+field.key" v-model="form[field.key]" :maxlength="field.max" :disabled="busy||!!pending" :placeholder="field.key==='sampledAt'?'2026-11-01T08:00:00+08:00':t('按原报告填写，不推测缺失内容')" auto-height/></view><button class="primary" :disabled="busy" @tap="preview">{{ t('预览并核对来源 →') }}</button><button :disabled="busy" @tap="stage='list'">{{ t('返回列表，保留当前输入') }}</button></template>
<template v-else-if="stage==='preview'"><text class="copy">{{ t('尚未提交。请核对原报告来源、采样时区、方法、结果与单位。') }}</text><view v-for="field in fields" :key="field.key" class="row"><text>{{ t(field.label) }}</text><text>{{form[field.key]||t('未补充')}}</text></view><button class="primary" :disabled="busy" @tap="save">{{pending?t('继续本次保存'):t('确认保存报告资料')}}</button><button :disabled="busy||!!pending" @tap="stage='edit'">{{ t('返回修改') }}</button><button :disabled="busy" @tap="stage='list'">{{ t('返回列表，保留本次内容') }}</button></template>
<template v-else-if="stage==='carry'"><text class="heading">{{ t('带入哪份报告，') }}<br/>{{ t('先由你选。') }}</text><view class="carry-summary"><text>{{sourceValue(selected?.declared?.projectName)}}</text><text class="copy">{{sourceTime(selected)}}</text><text class="copy">{{selected?.withdrawn?t('资料已撤回，不再带入'):t('用户提供资料，来源与有效性待核验')}}</text></view><V2XiaoqingManage v-if="selected&&!selected.withdrawn" :report-id="selected.id"/><text class="copy">{{ t('这里只选择报告入口。进入后先选择话题并确认本次范围，不自动发送报告，也不扩大长期记忆或对外分享。') }}</text><button class="row" @tap="stage='list'">{{ t('查看检测记录 ›') }}</button><button @tap="stage='detail'">{{ t('返回原报告 ›') }}</button></template><template v-else-if="stage==='limits'"><V2ReportSourceDetails :record="selected" limits @back="stage='detail'" @carry="stage='carry'"/></template><template v-else><V2ReportSourceDetails :record="selected" @limits="stage='limits'"/><button v-if="!busy&&!selected?.withdrawn" class="row" @tap="stage='carry'">{{ t('带这份报告问小轻 ›') }}</button><text class="copy">{{ t('带入入口不代表授权。选择话题后，还需确认本次使用的资料范围。') }}</text><button v-if="!selected?.withdrawn" :disabled="busy" @tap="confirmWithdraw=true">{{ t('撤回这份资料') }}</button><view v-if="confirmWithdraw"><text class="copy">{{ t('确认撤回当前版本？后续解释需重新核对资料范围；不会删除其他身体记录。') }}</text><button :disabled="busy" @tap="withdraw">{{ t('确认撤回') }}</button><button @tap="confirmWithdraw=false">{{ t('取消') }}</button></view><button :disabled="busy" @tap="stage=detailOrigin;confirmWithdraw=false">{{detailOrigin==='history'?t('返回检测历史'):t('返回报告列表')}}</button></template></view></template>
<style scoped>.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;margin:32rpx 0}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:24rpx 0}.row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:24rpx;align-items:center;border-bottom:1rpx solid #dce5eb;padding:20rpx 0;font-size:var(--v2-body-size,32rpx);line-height:1.8;overflow-wrap:anywhere}.row text:last-child{color:#526b7c}textarea{box-sizing:border-box;width:100%;min-height:88rpx;padding:24rpx;background:#f7fafb;border-radius:20rpx;font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#163348}button{background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;margin:24rpx 0;text-align:left}button::after{border:0}.primary{height:auto;white-space:normal;background:#d5e7f3;padding:26rpx;border-radius:24rpx;text-align:center}button[disabled]{opacity:.55}.report-summary{flex:1;min-width:0}.report-summary text{display:block}.report-summary .report-meta{font-size:var(--v2-caption-size,26rpx);color:#526b7c;margin-top:8rpx;line-height:1.8;overflow-wrap:anywhere}.carry-summary{padding:28rpx;background:rgba(255,255,255,.75);border-radius:24rpx;font-size:var(--v2-body-size,32rpx);overflow-wrap:anywhere}</style>

<style scoped>.report-state-note{margin:28rpx 0;padding:36rpx;border-radius:36rpx;background:rgba(255,255,255,.72)}.report-state-note .copy{margin:0;color:#163348}</style>
