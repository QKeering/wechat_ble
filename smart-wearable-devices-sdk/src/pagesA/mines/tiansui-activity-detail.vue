<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import {ref,watch} from 'vue';
import {useI18n} from '@/i18n';
import {useUserStore} from '@/stores/user';import {getFullUrl} from '@/utils/utils.js';import {onLoad} from '@dcloudio/uni-app';import {activityRequest} from '@/common/tiansuiActivities';
import {activityStatusLabel,activityTime} from './activityPresentation';
const { t } = useI18n();
const failed=ref<Record<string,boolean>>({});
const item=ref<any>(null),error=ref('');let id='';async function load(){item.value=null;error.value='';try{const data=await activityRequest('/'+encodeURIComponent(id));item.value=data;
 if(data.status!=='withdrawn')await activityRequest('/'+encodeURIComponent(id)+'/read?notice='+data.notification_version,'POST');}catch(e:any){error.value=e.message;}}
onLoad((query:any)=>{id=String(query?.id||'');load();});
const account=useUserStore();watch(()=>[account.token,account.userInfo?.id],()=>{item.value=null;error.value=t('账号已切换，请返回重新进入');});
</script>
<template><view class="page"><view v-if="error" class="notice"><text>{{error}}</text><button @tap="load">{{ t('重新加载') }}</button></view>
<view v-if="item"><view v-if="item.status==='withdrawn'" class="notice">{{ t('活动已下架') }}</view><view v-else>
<image v-if="item.cover&&!failed.cover" class="cover" :src="getFullUrl(item.cover)" mode="aspectFill" @error="failed.cover=true"/>
<view class="intro"><text class="status">{{ activityStatusLabel(item.status) }}</text><text class="title">{{item.title}}</text><text class="meta">{{activityTime(item.start_time,item.end_time)}}</text><text v-if="item.format==='online'||item.location" class="meta">{{item.format==='online'?t('线上活动'):item.location}}</text><text v-if="item.organizer" class="meta">{{ t('主办方 · {name}', { name: item.organizer }) }}</text><text v-if="item.summary" class="summary">{{item.summary}}</text></view>
<view class="reading"><template v-if="item.content_blocks?.length"><view v-for="(block,index) in item.content_blocks" :key="index" class="block"><text v-if="block.type==='text'" class="paragraph">{{block.text}}</text><template v-else-if="block.type==='image'"><image v-if="!failed[String(index)]" class="body-image" :src="getFullUrl(block.path)" mode="widthFix" @error="failed[String(index)]=true"/><text v-else class="image-failed">{{ t('图片加载失败') }}</text><text v-if="block.alt" class="caption">{{block.alt}}</text></template></view></template><text v-else-if="item.body" class="paragraph">{{item.body}}</text>
<view v-if="item.contact" class="contact"><text class="contact-title">{{ t('活动联系') }}</text><text>{{item.contact}}</text></view></view></view></view>
</view></template>
<style scoped>
.page{background:#f4f7f9;min-height:100vh;color:#163348;padding-bottom:80rpx}.cover{width:100%;height:422rpx;display:block}.intro{padding:36rpx 34rpx;background:#fff}.status{display:block;color:#347164;font-size:26rpx;margin-bottom:16rpx}.title{display:block;font-size:44rpx;font-weight:600;line-height:1.45;margin-bottom:28rpx;word-break:break-all}.meta{display:block;font-size:28rpx;line-height:1.8;color:#607681}.summary{display:block;margin-top:28rpx;font-size:30rpx;line-height:1.9;color:#3d5969;border-top:1rpx solid #e7edf0;padding-top:28rpx}.reading{padding:36rpx 34rpx;background:#fff;margin-top:20rpx}.block{margin-bottom:28rpx}.paragraph{white-space:pre-wrap;line-height:1.95;font-size:30rpx;word-break:break-all;display:block}.body-image{width:100%;display:block;border-radius:12rpx}.caption{display:block;color:#73858f;font-size:24rpx;line-height:1.7;margin-top:12rpx}.image-failed{display:block;background:#eef2f4;padding:48rpx;text-align:center;color:#73858f}.contact{border-top:1rpx solid #e7edf0;margin-top:40rpx;padding-top:28rpx;font-size:28rpx;line-height:1.8}.contact-title{display:block;font-weight:600;margin-bottom:12rpx}.notice{padding:70rpx 34rpx;text-align:center;color:#607681}
</style>
