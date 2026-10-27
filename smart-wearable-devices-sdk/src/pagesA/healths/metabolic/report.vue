<script setup lang="ts">
import { ref } from 'vue';
import { onLoad } from '@dcloudio/uni-app';
import MetabolicObservationPage from './index.vue';
const assessmentId = ref('');
onLoad(query => { assessmentId.value = String(query?.assessmentId || ''); });
</script>
<template><MetabolicObservationPage v-if="assessmentId" :assessment-id="assessmentId" /><view v-else style="padding: 30rpx">未提供评估编号，请返回历史列表选择。</view></template>
