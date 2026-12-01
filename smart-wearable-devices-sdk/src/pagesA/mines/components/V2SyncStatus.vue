<script setup lang="ts">
import {computed,ref,watch} from 'vue';
const detailsOpen=ref(false),recoveryOpen=ref(false);
import {useRingStore} from '@/stores';
import {getBoundRingIdentity} from '@/utils/ringBinding';
import {syncStatus} from './syncStatus';
const props=defineProps<{bound:Record<string,any>|null;loading:boolean}>();
const emit=defineEmits<{(event:'title',title:string):void}>();
const ring=useRingStore();
const normal=(value:unknown)=>{if(typeof value!=='string')return '';const mac=value.trim().replace(/[:-]/g,'');return /^[0-9a-f]{12}$/i.test(mac)?mac.toLowerCase():'';};
const state=computed(()=>{const bound=normal(getBoundRingIdentity(props.bound)),current=normal(getBoundRingIdentity(ring.deviceInfo));return syncStatus(!props.loading&&!!bound&&bound===current,ring.isConnected,ring.latestMetrics.historyStatus,ring.uploadingStatus);});
watch(()=>state.value.failed,failed=>emit('title',failed?'同步与记录':'设备与同步'),{immediate:true});
const go=(url:string)=>uni.navigateTo({url});
const records=()=>uni.switchTab({url:'/pages/health/health'});
</script>
<template><view><text class="heading">{{state.failed?'这次没同步好，':'连接与同步，'}}<br/>{{state.failed?'已有记录仍在。':'分别看清楚。'}}</text>
<text class="copy">{{state.failed?'本次同步尚未完成。':'连接、读取和上传状态分别核对。'}}最近完整同步成功时间尚未确认。</text>
<button v-if="!state.failed" class="row" @tap="go('/pagesA/mines/connectDevice')"><text>戒指绑定与连接</text><text>{{state.connection}} ›</text></button><text v-if="!state.failed" class="copy">电量与固件以设备页本次读取为准。</text><button class="primary" @tap="go('/pagesA/mines/device')">检查连接与同步 →</button><button v-if="!state.failed" class="row" @tap="go('/pagesA/mines/device')"><text>固件与设备操作</text><text>设备页核对 ›</text></button><button @tap="records">查看已有历史 ›</button><button @tap="go('/pagesA/mines/v2Center?section=feelings')">先记录今天的感受 ›</button><button class="row" :aria-expanded="recoveryOpen" @tap="recoveryOpen=!recoveryOpen;detailsOpen=true"><text>同步失败与恢复</text><text>{{recoveryOpen?'收起':'查看'}} ›</text></button><view v-if="recoveryOpen"><text class="copy">先核对当前戒指连接，再分别查看历史读取和记录上传。读取或上传结束不等于云端处理完成，未确认的时间保持为空。</text><text class="copy">请保留已有记录；到设备页核对具体错误后再选择重试，不必先解绑。查看本页不会自动重连、同步或上传。</text></view>
<button :aria-expanded="detailsOpen" @tap="detailsOpen=!detailsOpen">{{detailsOpen?'收起同步详情':'查看同步详情'}} {{detailsOpen?'⌃':'⌄'}}</button>
<view v-if="detailsOpen"><view class="row"><text>绑定设备</text><text>{{bound?.deviceName||bound?.bleName||bound?.mac||'尚未确认'}}</text></view><view class="row"><text>设备连接</text><text>{{state.connection}}</text></view><view class="row"><text>历史读取</text><text>{{state.reading}}</text></view><view class="row"><text>记录上传</text><text>{{state.uploading}}</text></view><view class="row"><text>最近完整同步成功</text><text>时间尚未确认</text></view><button @tap="go('/pagesA/mines/connectDevice')">连接戒指 ›</button><text class="copy">本机状态不代表云端处理完成。查看本页不会重新读取戒指或上传数据；确认设备后再选择同步。</text></view></view></template>
<style scoped>.heading{font-weight:400;display:block;font-size:var(--v2-heading-size,40rpx);line-height:1.6;margin:32rpx 0}.copy{display:block;color:#526b7c;font-size:var(--v2-caption-size,27rpx);line-height:1.8;margin:24rpx 0}.row{display:flex;flex-wrap:wrap;justify-content:space-between;gap:24rpx;align-items:center;min-height:52px;border-bottom:1rpx solid #dce5eb;font-size:var(--v2-body-size,28rpx)}.row text:last-child{color:#526b7c;text-align:right;overflow-wrap:anywhere}button{background:transparent;color:#225b83;font-size:var(--v2-body-size,28rpx);line-height:1.6;min-height:44px;margin:24rpx 0;text-align:left}button::after{border:0}.primary{height:auto;white-space:normal;background:#d5e7f3;border-radius:26rpx;padding:26rpx;text-align:center}</style>
