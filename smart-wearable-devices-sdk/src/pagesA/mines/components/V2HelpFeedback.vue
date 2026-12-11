<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {computed,ref,watch,onUnmounted} from 'vue';
import { useI18n } from '@/i18n';
import {useUserStore} from '@/stores/user';
const user=useUserStore(),query=ref(''),opened=ref(''),description=ref(''),toolsOpen=ref(false),searchOpen=ref(false),opening=ref(false),message=ref('');
const { t } = useI18n();
const descriptionLength=computed(()=>Array.from(description.value.trim()).length);
function toggleSearch(){searchOpen.value=!searchOpen.value;if(!searchOpen.value)query.value='';}
const owner=()=>JSON.stringify([user.userInfo?.id,user.token]);
let live=true,generation=0;
const questions=[
 {id:'sync',title:'为什么设备连接后还没数据？',keywords:'蓝牙 连接 戒指 同步 数据 记录',answer:'连接成功只表示通信就绪。历史读取、记录上传和云端处理需分别核对；上传结束不等于数据已可查看。未确认时保留未知，已有历史仍可查看，缺失不补0。'},
 {id:'score',title:'感觉很好却评分不高，怎么办？',keywords:'感受 感觉 评分 分数 睡眠',answer:'先保留你的感受，再查看本晚记录与实际评分依据。资料不足时不编造扣分原因，也不把分数作为病因或否定主观感受。'}
];
const visibleQuestions=computed(()=>{const words=query.value.trim().toLowerCase().split(/\s+/).filter(Boolean);return questions.filter(q=>words.every(word=>(q.title+q.keywords+q.answer+t(q.title)+t(q.answer)).toLowerCase().includes(word)));});
const go=(url:string)=>uni.navigateTo({url});
function previewFeedback(){
 if(opening.value||!live)return;
 const text=description.value.trim();
 if(Array.from(text).length<10){message.value=t('请至少填写10个字，方便定位问题');return;}
 const session=owner(),id=generation,current=()=>live&&session===owner()&&id===generation;opening.value=true;message.value='';
 try{uni.navigateTo({url:'/pagesA/mines/onlineFeedback?source=v2_help',success:result=>{if(!current())return;try{if(typeof result?.eventChannel?.emit!=='function')throw Error(t('预览通道不可用'));result.eventChannel.emit('prefillFeedback',{description:text});}catch{message.value=t('预览内容未传递，原文已保留，请返回重试');uni.showToast({title:t('预览内容未传递，请返回重试'),icon:'none'});}},fail:()=>{if(current())message.value=t('未能打开预览，反馈内容已保留，请重试');},complete:()=>{if(current())opening.value=false;}});}catch{opening.value=false;message.value=t('未能打开预览，反馈内容已保留，请重试');}
}
watch(owner,()=>{generation++;query.value='';searchOpen.value=false;opened.value='';description.value='';toolsOpen.value=false;opening.value=false;message.value='';},{flush:'sync'});
onUnmounted(()=>{live=false;generation++;});
</script>
<template><view>
 <text class="heading">{{ t('把问题说清楚，') }}<br/>{{ t('我们才能一起往前。') }}</text>
 <button class="search-toggle" :aria-expanded="searchOpen" @tap="toggleSearch"><uv-icon name="search" size="16" color="#225b83"/><text>{{searchOpen?t('收起搜索'):t('搜索帮助')}}</text></button>
 <input v-if="searchOpen" v-model="query" class="search" maxlength="80" :placeholder="t('搜索连接、同步或评分问题')" :aria-label="t('搜索帮助问题')"/>
 <button v-if="searchOpen&&query" class="clear" @tap="query=''">{{ t('清除搜索') }}</button>
 <text v-if="!visibleQuestions.length" class="copy" role="status">{{ t('没有匹配的问题。可换个关键词，或在下方描述你的问题。') }}</text>
 <view v-for="item in visibleQuestions" :key="item.id"><button class="question" :aria-expanded="opened===item.id" @tap="opened=opened===item.id?'':item.id"><uv-icon :name="opened===item.id?'arrow-down-fill':'arrow-right'" size="10" color="#225b83"/><text>{{ t(item.title) }}</text></button><text v-if="opened===item.id" class="copy">{{ t(item.answer) }}</text></view>
 <label for="help-feedback-description" class="label">{{ t('反馈内容') }}</label><textarea id="help-feedback-description" v-model="description" :disabled="opening" maxlength="500" class="description" :placeholder="t('描述遇到的问题与操作步骤')"/>
 <text class="copy feedback-count">{{ t('{count} / 500 · 至少10个字', { count: descriptionLength }) }}</text>
 <text v-if="message" class="copy" role="status">{{message}}</text>
 <button class="primary" :disabled="opening||descriptionLength<10" @tap="previewFeedback">{{opening?t('正在打开预览…'):t('预览反馈内容 →')}}</button>
 <text class="copy">{{ t('预览不发送。不自动附带健康记录，图片与设备信息可在预览前另行选择。') }}</text>
 <button :aria-expanded="toolsOpen" @tap="toolsOpen=!toolsOpen">{{ t('相关帮助与设置') }} {{toolsOpen?'⌃':'⌄'}}</button>
 <view v-if="toolsOpen"><button @tap="go('/pagesA/mines/guide')">{{ t('使用指南 ›') }}</button><button @tap="go('/pagesA/mines/v2Center?section=sync')">{{ t('同步没有完成 ›') }}</button><button @tap="go('/pagesA/mines/v2Center?section=alternatives')">{{ t('权限与替代方式 ›') }}</button><button @tap="go('/pagesA/mines/v2Center?section=age')">{{ t('年龄结果怎么理解 ›') }}</button></view>
</view></template>
<style scoped>
.heading{display:block;font-size:var(--v2-heading-size,44rpx);font-weight:400;line-height:1.6;margin:32rpx 0 42rpx;color:#163348}.copy,.label{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:24rpx 0;overflow-wrap:anywhere}.search,.description{box-sizing:border-box;width:100%;background:rgba(255,255,255,.8);border-radius:20rpx;padding:24rpx;color:#163348;font-size:var(--v2-body-size,32rpx);line-height:1.7}.search{height:100rpx;min-height:44px;margin:24rpx 0}.description{min-height:220rpx}.label{margin-top:42rpx}button{background:transparent;color:#225b83;font-size:var(--v2-caption-size,28rpx);line-height:1.7;min-height:44px;margin:20rpx 0;padding:16rpx 0;text-align:left}button::after{border:0}.primary{padding:24rpx;background:#d5e7f3;border-radius:26rpx;text-align:center;margin-top:32rpx}.clear{font-size:var(--v2-caption-size,26rpx)}button[disabled]{opacity:.55}
.question{display:flex;align-items:center;gap:10rpx}.question text{min-width:0;overflow-wrap:anywhere}.search-toggle{display:flex;align-items:center;gap:12rpx;margin:0 0 16rpx;padding:8rpx 0}.feedback-count{margin:8rpx 0 0}.primary{font-size:var(--v2-body-size,32rpx)}
</style>
