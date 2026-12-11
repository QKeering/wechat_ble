<script setup lang="ts">
import '@/pagesA/healths/i18n/pack';
import { ref, watch, onScopeDispose } from 'vue';
import { useI18n } from '@/i18n';
import { onShow } from '@dcloudio/uni-app';
import { useMetabolicObservation } from '@/composables/useMetabolicObservation';
import { grantMetabolicConsent, resumeMetabolicConsent } from '@/api/metabolic';
const { capabilities, accessible, loading, error, load, user } = useMetabolicObservation(false);
const { t } = useI18n();
const dob = ref(''), timezone = ref('Asia/Shanghai'), sex = ref(''), historyDate = ref('');
const height = ref(''), weight = ref(''), agreed = ref(false), confirmed = ref(false);
const busy = ref(false), message = ref('');
const today = new Date().toISOString().slice(0, 10);
const labels = [t('女'), t('男'), t('其他'), t('暂不提供')];
const values = ['female', 'male', 'other', 'unknown'];
const sexIndex = ref(-1);
const chooseSex = (event: any) => { sexIndex.value = Number(event.detail.value); sex.value = values[sexIndex.value]; };
const checked = (event: any, target: 'agreed' | 'confirmed') => { const yes = Array.isArray(event.detail.value) && event.detail.value.includes('yes'); if (target === 'agreed') agreed.value = yes; else confirmed.value = yes; };
const owner = () => JSON.stringify([user.userInfo?.id, user.token]);
let generation = 0;
onScopeDispose(() => { ++generation; });
watch(owner, () => { ++generation; dob.value = ''; sex.value = ''; sexIndex.value = -1; historyDate.value = ''; height.value = ''; weight.value = ''; agreed.value = false; confirmed.value = false; message.value = ''; busy.value = false; }, { flush: 'sync' });
onShow(load);
const submit = async (resume = false) => {
  if (busy.value || !accessible.value) return;
  if (!resume && (!dob.value || !sex.value || !historyDate.value || !agreed.value || !confirmed.value)) { message.value = t('请填写必填资料并主动确认用途'); return; }
  const activeOwner = owner(), request = ++generation;
  busy.value = true; message.value = '';
  try {
    const profile: Record<string, unknown> = { dob: dob.value, sex: sex.value, timezone: timezone.value };
    if (height.value) profile.heightCm = Number(height.value);
    if (weight.value) profile.weightKg = Number(weight.value);
    const result = resume ? await resumeMetabolicConsent() : await grantMetabolicConsent({ profile,
      textVersion: capabilities.value?.consent?.textVersion, historyFrom: new Date(historyDate.value + 'T00:00:00').toISOString(), agreed: agreed.value, profileConfirmed: confirmed.value });
    if (owner() !== activeOwner || request !== generation) return;
    message.value = result.state === 'succeeded' ? t('授权已生效，可返回查看资料准备状态') : t('授权结果暂未确认，可继续原授权请求；不会重新记录同意时间');
    agreed.value = false; confirmed.value = false;
    await load();
  } catch (e) { if (owner() === activeOwner && request === generation) message.value = e instanceof Error ? e.message : t('提交暂未完成'); }
  finally { if (owner() === activeOwner && request === generation) busy.value = false; }
};
</script>
<template>
  <view class="consent-page">
    <text class="title">{{ t('代谢资料与授权') }}</text>
    <text v-if="capabilities?.dataKind === 'synthetic'" class="notice">{{ t('模拟联调账号 · 请使用隔离测试档案，不填写真实个人健康资料') }}</text>
    <text v-if="loading">{{ t('正在获取授权状态…') }}</text><text v-if="error">{{ error }}</text>
    <template v-if="accessible && capabilities?.consent">
      <view class="card"><text class="label">{{ t('用途与影响') }}</text><text>{{ capabilities.consent.text }}</text><text>{{ t('文本版本：{version}', { version: capabilities.consent.textVersion }) }}</text>
        <text>{{ t('当前状态：{status}', { status: capabilities.consentState === 'granted' ? t('已授权') : capabilities.consentState === 'revoked' ? t('已撤回') : capabilities.consentState === 'revoking' ? t('撤回处理中') : capabilities.consentState === 'pending' ? t('授权结果待确认') : t('未授权') }) }}</text>
        <text v-if="capabilities.consent.acceptedAt">{{ t('同意时间：{time}', { time: capabilities.consent.acceptedAt }) }}</text><text v-if="capabilities.consent.historyFrom">{{ t('历史起点：{time}', { time: capabilities.consent.historyFrom }) }}</text>
      </view>
      <button v-if="capabilities.consentState === 'pending'" :disabled="busy" @tap="submit(true)">{{ t('继续原授权请求') }}</button>
      <view v-if="['required', 'revoked'].includes(capabilities.consentState || '')" class="card">
        <text class="label">{{ t('请本人填写并确认') }}</text>
        <picker mode="date" :end="today" @change="dob = $event.detail.value"><view class="field">{{ t('出生日期：{date}', { date: dob || t('请选择（必填）') }) }}</view></picker>
        <picker :range="labels" :value="Math.max(0, sexIndex)" @change="chooseSex"><view class="field">{{ t('性别：{sex}', { sex: sexIndex < 0 ? t('请选择（必填）') : labels[sexIndex] }) }}</view></picker>
        <text>{{ t('时区（IANA，必填）') }}</text><input v-model="timezone" class="field" placeholder="Asia/Shanghai" />
        <picker mode="date" :end="today" @change="historyDate = $event.detail.value"><view class="field">{{ t('授权历史起点：{date}', { date: historyDate || t('请选择（手机本地日期）') }) }}</view></picker>
        <input v-model="height" class="field" type="digit" :placeholder="t('身高 cm（选填，未知留空）')" />
        <input v-model="weight" class="field" type="digit" :placeholder="t('体重 kg（选填，未知留空）')" />
        <checkbox-group @change="checked($event, 'confirmed')"><label><checkbox value="yes" :checked="confirmed" />{{ t('以上资料由本人核实，未直接采用注册默认资料') }}</label></checkbox-group>
        <checkbox-group @change="checked($event, 'agreed')"><label><checkbox value="yes" :checked="agreed" />{{ t('我已阅读并同意上述代谢研究观察、结果返回与数据存储用途') }}</label></checkbox-group>
        <text>{{ t('不包含模型训练授权。不同意可直接返回，不影响其他功能。') }}</text>
        <button :disabled="busy || !agreed || !confirmed" @tap="submit(false)">{{ busy ? t('提交中…') : t('同意并提交') }}</button>
      </view>
      <text v-if="capabilities.consentState === 'granted'">{{ t('如需变更活跃档案，请联系支持核查；不会自动撤回再授权。撤回入口位于代谢观察首页。') }}</text>
    </template>
    <text v-if="message" class="notice">{{ message }}</text>
    <button :disabled="busy || loading" @tap="load">{{ t('刷新状态') }}</button>
  </view>
</template>
<style scoped>
.consent-page{padding:32rpx;background:#faf8f4;min-height:100vh;color:#102640}.title{display:block;font-size:38rpx;font-weight:600}.card{padding:30rpx;background:white;border-radius:28rpx;margin:24rpx 0}.card text,.consent-page>text{display:block;font-size:26rpx;line-height:1.8;margin-bottom:16rpx}.label{font-weight:600;font-size:30rpx!important}.field{padding:22rpx 10rpx;border-bottom:1rpx solid #dce5ee;margin-bottom:20rpx;font-size:28rpx;height:auto;min-height:50rpx}label{display:block;font-size:26rpx;line-height:1.8;margin:24rpx 0}button{font-size:28rpx;border-radius:24rpx;background:#e6eef8;color:#2459b8;margin:24rpx 0}.notice{background:#e8eefb;padding:20rpx;border-radius:18rpx}
</style>
