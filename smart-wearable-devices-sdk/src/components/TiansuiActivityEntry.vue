<script setup lang="ts">
defineProps<{classic?:boolean}>();
import {ref,watch,onMounted} from 'vue';import {onShow} from '@dcloudio/uni-app';
import {useUserStore} from '@/stores/user';import {activityRequest} from '@/common/tiansuiActivities';
import {useI18n} from '@/i18n';
const {t}=useI18n();
const user=useUserStore(),eligible=ref(false),unread=ref(0),error=ref('');let revision=0;
async function refresh(){const current=++revision;eligible.value=false;unread.value=0;error.value='';if(!user.token)return;
 try{const data=await activityRequest('?limit=1');if(current===revision){eligible.value=data.eligible;unread.value=data.unread;}}catch(e:any){if(current===revision&&user.token)error.value=e.message||t('活动暂不可用');}}
watch(()=>[user.token,user.userInfo?.id],refresh,{immediate:true});onShow(refresh);onMounted(refresh);
const openActivities=()=>uni.navigateTo({url:'/pagesA/mines/tiansui-activities'});
</script>
<template><view class="activity-entry" :class="{classic}" role="button" @tap="openActivities"><view class="activity-icon" aria-hidden="true"><view class="activity-icon__bow left"/><view class="activity-icon__bow right"/><view class="activity-icon__lid"/><view class="activity-icon__box"/><view class="activity-icon__ribbon"/></view><text class="activity-title">{{ t('轻刻活动') }}</text><text v-if="eligible&&unread" class="badge">{{unread>99?'99+':unread}}</text><uv-icon name="arrow-right" color="#102640" size="15"/></view></template>
<style scoped>
.activity-entry{display:flex;align-items:center;flex-wrap:nowrap;gap:20rpx;padding:26rpx 0;min-height:100rpx;box-sizing:border-box;border-bottom:1rpx solid #dce5eb;color:#163348;font-size:var(--v2-body-size,32rpx)}
.activity-title{flex:1 1 0;min-width:0;line-height:1.7;font-size:inherit;font-weight:400}
.activity-error{flex:0 1 auto;max-width:38%;text-align:right;font-size:var(--v2-caption-size,26rpx);line-height:1.7;color:#526b7c}
.badge{flex-shrink:0;background:#d83f45;color:white;border-radius:24rpx;padding:2rpx 12rpx;font-size:24rpx;line-height:1.5}
.activity-icon{position:relative;flex:0 0 40rpx;width:40rpx;height:40rpx;box-sizing:border-box;color:#526b7c}
.activity-icon__lid{position:absolute;left:3rpx;top:14rpx;width:34rpx;height:9rpx;border:2rpx solid currentColor;box-sizing:border-box}
.activity-icon__box{position:absolute;left:6rpx;top:22rpx;width:28rpx;height:15rpx;border:2rpx solid currentColor;border-top:0;box-sizing:border-box}
.activity-icon__ribbon{position:absolute;left:19rpx;top:14rpx;width:2rpx;height:23rpx;background:currentColor}
.activity-icon__bow{position:absolute;top:5rpx;width:12rpx;height:10rpx;border:2rpx solid currentColor;box-sizing:border-box}
.left{left:9rpx;border-radius:8rpx 8rpx 0 8rpx;}
.right{left:19rpx;border-radius:8rpx 8rpx 8rpx 0;}
.classic{background:#fff;border:0;border-radius:50rpx;margin-bottom:30rpx;padding:30rpx 40rpx;gap:30rpx}.classic .activity-title{font-size:36rpx;color:#111}
</style>
