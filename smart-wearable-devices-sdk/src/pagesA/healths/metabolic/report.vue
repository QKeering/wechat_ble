<script setup lang="ts">
import '@/pagesA/healths/i18n/pack';
import { ref } from 'vue';
import { useI18n } from '@/i18n';
import { onLoad } from '@dcloudio/uni-app';
import MetabolicObservationPage from './index.vue';
const { t } = useI18n();
const assessmentId = ref('');
onLoad(query => { assessmentId.value = String(query?.assessmentId || ''); });
</script>
<template><MetabolicObservationPage v-if="assessmentId" :assessment-id="assessmentId" /><view v-else style="padding: 30rpx">{{ t('未提供评估编号，请返回历史列表选择。') }}</view></template>
