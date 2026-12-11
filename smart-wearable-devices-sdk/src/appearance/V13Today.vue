<script setup lang="ts">
const lakeImage = '/static/appearance-v13/morning-lake.jpg';
import { useDisplayPreferences } from './displayPreferences';
const { displayStyle,motionClass}=useDisplayPreferences();
const { t, tt } = useI18n();
import { computed, ref, watch, nextTick, onUnmounted } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { useUserStore } from '@/stores/user';
import { localDate } from './useBodyRecords';
import { FEELINGS, feelingStorageKey, readFeelingRecords, saveFeelingRecord, type FeelingRecord } from './feelingRecord';
import V2SmallPlan from './V2SmallPlan.vue';
import AiLab from '@/pages/awareness/aiLab.vue';
import V2XiaoqingManage from '@/pagesA/mines/components/V2XiaoqingManage.vue';
import V13Header from './V13Header.vue';
import { useI18n } from '@/i18n';
import { optionalNumber, durationParts, dailySleepMinutes, invalidDailySleepMinutes } from './preferences';

const props = defineProps<{ pageScrollTop?:number; sleepMinutes: number; sleepScore?: number | null; goalMinutes?: number | null; date: string; status: string; connected?: boolean; battery?: string; suspicious?: boolean; showCycle?: boolean }>();
const emit = defineEmits<{ (e: 'sleep'): void; (e: 'body'): void; (e: 'connect'): void; (e: 'cycle'): void }>();
const openReference=()=>uni.navigateTo({url:`/pagesA/mines/v2Center?section=reference&date=${encodeURIComponent(props.date)}`});
const openWeekReview=()=>uni.navigateTo({url:'/pagesA/mines/weekReview'});
const referenceOpen=ref(false),feelingsOpen=ref(false),todayMoreOpen=ref(false),nextMode=ref<'choices'|'observe'>('choices');
const panel = ref<'today' | 'explain' | 'next' | 'plan' | 'review'>('today');

/** 供页面处理 Android 物理返回键：先退回今日主面板，而不是直接退出 Tab。 */
const handleBack = () => {
  if (panel.value !== 'today') {
    panel.value = 'today';
    return true;
  }
  if (referenceOpen.value) {
    referenceOpen.value = false;
    return true;
  }
  if (feelingsOpen.value) {
    feelingsOpen.value = false;
    return true;
  }
  if (todayMoreOpen.value) {
    todayMoreOpen.value = false;
    return true;
  }
  return false;
};

defineExpose({ handleBack });
const panelPositions=new Map<string,number>();let panelRevision=0,resetPanelPosition=false;
onUnmounted(()=>{panelRevision++;});
watch(panel,async(next,previous)=>{if(next==='next')nextMode.value='choices';if(!resetPanelPosition)panelPositions.set(previous,Math.max(0,props.pageScrollTop||0));const id=++panelRevision;await nextTick();if(id===panelRevision)uni.pageScrollTo({scrollTop:panelPositions.get(next)||0,duration:0});});

const batteryLabel = computed(() => {
  const value = String(props.battery || '').trim();
  if (!value || ['-', '--'].includes(value)) return t('电量尚未确认');
  return value.includes('充电') ? value : t('电量 {battery}', { battery: value });
});
const sleepParts=computed(()=>durationParts(props.sleepMinutes));
const score = computed(() => {const value=optionalNumber(props.sleepScore);return hasSleep.value&&value!=null&&value<=100?value:null;});
const user = useUserStore();
const records = ref<FeelingRecord[]>([]), saved = ref(''), reviewOpen = ref(false),feelingsReady=ref(false);
const today = ref(localDate());
const storageKey = computed(() => user.token ? feelingStorageKey(user.userInfo?.id) : '');
const current = computed(() => records.value.find(r => r.date === today.value));
const feeling = computed(() => current.value?.feeling || '');
const restore = () => { today.value = localDate(); records.value = []; saved.value = '';feelingsReady.value=false; if (storageKey.value) { try { const raw=uni.getStorageSync(storageKey.value),next=readFeelingRecords(raw);if(raw!=null&&raw!==''&&(!Array.isArray(raw)||next.length!==raw.length||new Set(next.map(r=>r.date)).size!==next.length))throw Error();records.value=next;feelingsReady.value=true; } catch (_) { saved.value = t('本机记录暂时无法完整读取，请重试；原记录未修改'); } } };
watch(storageKey,()=>{resetPanelPosition=true;panelPositions.clear();panelRevision++;panel.value='today';void nextTick(()=>{resetPanelPosition=false;});referenceOpen.value=false;feelingsOpen.value=false;todayMoreOpen.value=false;reviewOpen.value=false;restore();},{immediate:true});
onShow(restore);
const recordFeeling = (value: string, nextStep = '') => {
  if (!storageKey.value) { uni.navigateTo({url:'/pages/login/login'}); return false; }
  if(!feelingsReady.value){saved.value=t('本机记录尚未完整读取，请先重新读取');return false;}
  try {
    const next = saveFeelingRecord(records.value, today.value, value, nextStep);
    uni.setStorageSync(storageKey.value, next);if(JSON.stringify(readFeelingRecords(uni.getStorageSync(storageKey.value)))!==JSON.stringify(next))throw Error(t('感受记录尚未确认保存')); records.value = next; saved.value = t('已保存在本机，可修改');return true;
  } catch (_) { saved.value = t('保存失败，请重试');return false; }
};
const chooseStep = (step: string) => { if(!recordFeeling(feeling.value, step))return; if (step === '睡眠记录') emit('sleep'); if (step === '身体记录') emit('body'); if (step === '暂不安排'||step === '先观察') panel.value = 'today'; };
const clearFeelings = () => { const requestedKey = storageKey.value; uni.showModal({title:t('清除本机感受记录'),content:t('仅清除当前账号在这台设备上的感受记录。'),success: result => { if (!result.confirm || !requestedKey || requestedKey !== storageKey.value) return; try { uni.removeStorageSync(storageKey.value);const retained=uni.getStorageSync(storageKey.value);if(retained!=null&&retained!==''&&(!Array.isArray(retained)||retained.length))throw Error(t('清除结果尚未确认')); records.value = []; saved.value = t('本机记录已清除'); } catch (_) { saved.value = t('清除失败，请重试'); } }}); };

const sleepUnconfirmed=computed(()=>!!props.suspicious||invalidDailySleepMinutes(props.sleepMinutes));
const hasSleep = computed(() => dailySleepMinutes(props.sleepMinutes)!=null&&!sleepUnconfirmed.value);
const dateLabel = computed(() => {
  const match = props.date.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? t('{month}月{day}日', { month: Number(match[2]), day: Number(match[3]) }) : props.date;
});
const difference = computed(() => {
  const goal = optionalNumber(props.goalMinutes);
  if (!hasSleep.value || !goal) return t('记录来自戒指同步');
  const delta = Math.round(props.sleepMinutes - goal);
  return delta === 0 ? t('与设置的睡眠目标一致') : delta < 0 ? t('比睡眠目标少{minutes}分钟', { minutes: Math.abs(delta) }) : t('比睡眠目标多{minutes}分钟', { minutes: Math.abs(delta) });
});
const title = computed(() => sleepUnconfirmed.value ? t('这次记录，还需要确认') : hasSleep.value ? (props.date === today.value ? t('昨晚的睡眠，留在这里') : t('{date}的睡眠记录', { date: dateLabel.value })) : props.date === today.value ? t('新的一天，从了解自己开始') : t('{date}暂无有效睡眠记录', { date: dateLabel.value }));
</script>

<template>
<V2SmallPlan v-if="panel === 'plan' || panel === 'review'" :review="panel === 'review'" @body="emit('body')" @close="panel = 'today'" />
  <view :style="displayStyle" :class="motionClass" v-else-if="panel !== 'today'" class="v13-page v2-detail">
    <V13Header :title="panel === 'explain' ? t('这晚的解读') : t('今天的下一步')" back :back-action="() => panel = 'today'" />
    <view class="v2-detail__content"><text class="v13-copy">{{ dateLabel }} · {{ panel === 'explain' ? t('本晚睡眠记录') : t('由你选择') }}</text>
      <template v-if="panel === 'explain'"><view class="v2-score">{{ score == null ? '—' : score }}<text v-if="score != null">{{ t('分 / 100') }}</text></view><text class="v13-heading">{{ t('先把记录看清楚，') }}<br/>{{ t('再对照你的感受。') }}</text><view class="v2-note">{{ t('评分与指标按已有记录呈现；未提供逐项贡献时，不将时长差异当成具体扣分。') }}</view><view class="v13-row" @tap="emit('sleep')"><text>{{ t('睡眠时长') }}</text><text v-if="hasSleep">{{ t('{hours}小时{minutes}分', { hours: sleepParts?.hours, minutes: sleepParts?.minutes }) }} ›</text><text v-else>{{ t('暂无有效睡眠记录') }} ›</text></view><text class="v13-copy">{{ difference }}</text><view v-if="feeling" class="v2-note feeling-quote">{{ t('你今天记录的是“{feeling}”。感受与设备记录分别保留。', { feeling: tt(feeling) }) }}</view><button class="v2-primary" @tap="panel = 'next'">{{ feeling ? t('为什么和我的感受不同？') : t('看看今天的下一步') }} →</button><button class="v13-today__more" @tap="feelingsOpen=true;panel='today'">{{ t('修改或补充我的感受 ›') }}</button><view class="v13-row" @tap="emit('sleep')"><text>{{ t('查看完整记录与评分因素') }}</text><text>›</text></view><button class="v13-today__more" :aria-expanded="referenceOpen" @tap="referenceOpen=!referenceOpen">{{ t('来源与个人参考') }} {{referenceOpen?'⌃':'⌄'}}</button><view v-if="referenceOpen" class="v2-note"><text>{{ t('自定睡眠目标、个人历史参考与评分依据分别核对。未提供参考窗口和有效样本时，不推算个人高低或扣分。') }}</text><button class="v13-today__more" @tap="openReference">{{ t('核对个人参考与本晚记录 ›') }}</button></view></template>
      <template v-else><text v-if="feeling" class="v13-copy">{{ t('已记录：{feeling}', { feeling: tt(feeling) }) }}</text><text class="v13-heading v2-next-title">{{feeling==='还好'?t('感觉还好，'):t('先听听自己的感受，')}}<br/>{{nextMode==='observe'?t('就留一点观察空间。'):t('也可以先不安排。')}}</text><text class="v13-copy">{{ t('这晚的差异不必立即变成任务。你可以先记录，也可以暂不安排。') }}</text><button v-if="nextMode==='choices'" class="v2-primary" @tap="panel='plan'">{{ t('主动看看接下来的安排 →') }}</button><button :class="nextMode==='observe'?'v2-primary':'v13-today__more'" @tap="nextMode==='choices'?nextMode='observe':feeling?chooseStep('先观察'):panel='today'">{{nextMode==='choices'?t('先观察，暂不安排'):t('先观察，回到今日 →')}}</button><view v-if="nextMode==='observe'" class="v13-row" @tap="panel = 'plan'"><text>{{ t('想主动梳理安排') }}</text><text>›</text></view><AiLab approved-only v2 /><V2XiaoqingManage reflection compact/><view class="v13-row" @tap="emit('body')"><text>{{ t('查看身体记录') }}</text><text>›</text></view><text v-if="saved" class="v13-copy" role="status">{{saved}}</text></template>
    </view>
  </view>
  <view v-else :style="displayStyle" :class="motionClass" class="v13-page v13-today">
    <V13Header :title="t('轻刻')" />
    <view class="v2-connection" @tap="emit('connect')"><text>{{ status }}</text><text v-if="connected" class="v2-connection__battery">{{ batteryLabel }}</text><uv-icon name="arrow-right" color="#526b7c" size="12" /></view>
    <view class="v13-today__hero">
      <image class="v13-today__lake" :src="lakeImage" mode="aspectFill" />
      <view class="v13-today__shade" />
      <view class="v13-today__foreground">

        <view class="v13-today__intro">
          <text class="v13-today__date">{{ dateLabel }}</text>
          
        </view>
        <view class="v13-today__record">
          <text class="v13-today__title">{{ hasSleep ? (date === today ? t('昨晚睡着时长') : t('这晚睡着时长')) : title }}</text>
          <view v-if="hasSleep" class="v13-today__duration"><view class="v13-today__duration-part"><text>{{ sleepParts?.hours }}</text><text class="v13-today__unit">{{ t('小时') }}</text></view><view class="v13-today__duration-part"><text>{{ sleepParts?.minutes }}</text><text class="v13-today__unit">{{ t('分') }}</text></view></view>
          <view v-else class="v13-today__duration v13-today__duration--empty">{{ sleepUnconfirmed ? t('数据待确认') : t('等待同步') }}</view>
          <text class="v13-today__reference">{{ hasSleep ? difference : t('连接戒指后，查看你的真实记录') }}</text><text v-if="hasSleep" class="v13-today__reference">{{ t('与自定目标比较，不代表个人历史参考或评分扣分。') }}</text>
          <view v-if="hasSleep" class="v2-card-score"><text>{{ t('本晚睡眠评分') }}</text><text>{{ score == null ? t('暂无评分') : score + ' / 100' }}</text></view>
          <button class="v13-today__button" @tap="hasSleep ? panel = 'explain' : emit('connect')">{{ hasSleep ? t('看懂这晚的记录') : t('查看戒指连接') }} <uv-icon name="arrow-right" color="#102640" size="15" /></button>
        </view>
      </view>
    </view>
    <view class="v13-today__content">
<view class="v13-row" role="button" :aria-expanded="feelingsOpen" @tap="feelingsOpen=!feelingsOpen"><view><text class="v13-copy">{{ t('设备之外，也听听你') }}</text><text>{{feeling?tt(feeling):t('记录今天的感受')}}</text></view><uv-icon :name="feelingsOpen?'arrow-up':'arrow-right'" color="#225b83" size="15"/></view><view v-if="feelingsOpen">
      <text class="v13-heading">{{ t('今天感觉怎么样？') }}</text><text class="v13-copy">{{ today }} · {{ t('本人感受') }}</text>
      <text class="v13-copy">{{ t('先给自己一点时间，听听身体的感受。') }}</text>
      <view class="v13-today__feelings">
        <button v-for="item in FEELINGS" :key="item" :class="{ selected: feeling === item }" @tap="recordFeeling(item)">{{ tt(item) }}</button>
      </view>
      <text v-if="saved" class="v13-copy" aria-live="polite">{{ saved }}</text><button v-if="storageKey&&!feelingsReady" @tap="restore">{{ t('重新读取本机感受记录') }}</button>
      <view v-if="feeling" class="v13-today__followup">
        <text class="v13-today__body-title">{{ t('这次想先看什么？') }}</text>
        <text class="v13-copy">{{ t('感受和数据回答不同问题。记录感受不会启动AI或授权长期记忆。') }}</text>
        <view class="v13-today__feelings"><button v-for="step in ['睡眠记录', '身体记录', '暂不安排']" :key="step" :class="{selected: current?.nextStep === step}" @tap="chooseStep(step)">{{ tt(step) }}</button></view>
        <text v-if="current?.nextStep === '暂不安排'" class="v13-copy">{{ t('已记录，不需要立即做出改变。') }}</text>
      </view>
      <text class="v13-copy">{{ t('感受仅保存在当前账号的本机，最多90天，不与其他设备同步。') }}</text>
      <view class="v13-row" role="button" @tap="reviewOpen = !reviewOpen"><text>{{ t('回看我的感受记录') }}</text><text>{{ reviewOpen ? t('收起') : t('展开') }}</text></view>
      <view v-if="reviewOpen"><text v-if="!records.length" class="v13-copy">{{ t('还没有本机记录') }}</text><view v-for="entry in records" :key="entry.date" class="v13-row"><view><text>{{ entry.date }} · {{ tt(entry.feeling) }}</text><text class="v13-copy">{{ entry.nextStep ? tt(entry.nextStep) : t('未安排下一步') }} · {{ t('第{version}版', { version: entry.version }) }}</text></view></view><button v-if="records.length" class="v13-today__clear" @tap="clearFeelings">{{ t('清除本机感受记录') }}</button></view>
</view><view class="v13-row" role="button" @tap="panel='plan'"><text>{{ t('今晚的小计划') }}</text><text>{{ t('需要时，再安排 ›') }}</text></view><AiLab approved-only v2 introduction/>
<button class="v13-today__more" :aria-expanded="todayMoreOpen" @tap="todayMoreOpen=!todayMoreOpen">{{todayMoreOpen?t('收起更多记录'):t('更多记录与回顾')}} {{todayMoreOpen?'⌃':'⌄'}}</button><view v-if="todayMoreOpen"><view class="v13-row" role="button" @tap="panel='next'"><text>{{ t('今天的下一步') }}</text><text>{{ t('由你选择') }} ›</text></view><view class="v13-row" role="button" @tap="openWeekReview"><text>{{ t('回顾一下') }}</text><text>{{ t('记录执行与感受 ›') }}</text></view>
      <view class="v13-today__body" role="button" @tap="emit('body')"><view><text class="v13-today__body-title">{{ t('查看身体记录') }}</text><text class="v13-copy">{{ t('查看睡眠、生命体征与活动记录') }}</text></view><uv-icon name="arrow-right" color="#225b83" size="18" /></view>
      <view v-if="showCycle" class="v13-row" role="button" @tap="emit('cycle')"><view><text>{{ t('生理周期') }}</text><text class="v13-row__caption">{{ t('查看或记录自己的周期') }}</text></view><uv-icon name="arrow-right" color="#225b83" size="16" /></view></view>
    </view>
  </view>
</template>

<style scoped>.v13-today__hero{position: relative;overflow: hidden}.v13-today__lake,.v13-today__shade{position: absolute;width: 100%;height: 100%;top: 0;left: 0}.v13-today__foreground{position: relative;z-index: 1}.v13-today__intro{display: flex;align-items: center;justify-content: space-between;gap: 20rpx}.v13-today__date{line-height: 1.6}.v13-today__title{font-family: inherit;display: block;line-height: 1.5}.v13-today__duration{font-family: inherit;line-height: 1.3;font-variant-numeric: tabular-nums}.v13-today__unit{font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;margin: 0 6rpx}.v13-today__duration--empty{font-family: inherit}.v13-today__reference{display: block;margin-top: 12rpx}.v13-today__button{display: flex;align-items: center;gap: 16rpx;padding: 0 34rpx;min-height: 44px;color: #102640;font-weight: 600}.v13-today__button::after{border: 0}.v13-today__content{padding: 58rpx 46rpx 48rpx}.v13-today__feelings{display: flex;gap: 16rpx;margin: 24rpx 0;flex-wrap: wrap}.v13-today__feelings button{margin: 0;padding: 0 26rpx;min-height: 44px;border-radius: 26rpx;color: #102640;background: #edf0ef}.v13-today__feelings button::after{border: 0}.v13-today__feelings button.selected{background: #dfe8f5;color: #225b83;box-shadow: inset 0 0 0 2rpx #225b83}.v13-today__body{display: flex;align-items: center;justify-content: space-between;gap: 18rpx;padding: 26rpx 30rpx;margin-top: 22rpx;border-radius: 24rpx;background: #eaf0f3}.v13-today__body-title{font-weight: 600;display: block}.v13-today__followup{margin: 24rpx 0;padding: 28rpx;background: #eef4f8;border-radius: 24rpx}.v13-today__clear{margin: 24rpx 0;color: #526b7c;background: #edf2f5}
</style>

<style scoped>.v13-today,.v2-detail{background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348;min-height:100vh}.v2-connection{display:flex;align-items:center;gap:12rpx;min-height:44px;margin:0 46rpx 22rpx;color:#526b7c}.v13-today__hero{min-height:0;margin:0 32rpx;border-radius:44rpx;color:#163348;background:#edf4f7}.v13-today__lake{height:100%;bottom:0;opacity:.66}.v13-today__shade{background:linear-gradient(180deg,rgba(238,246,250,.2),#f9fbfc 88%)}.v13-today__record{padding:6rpx 32rpx 32rpx}.v13-today__intro{padding:26rpx 32rpx 4rpx}.v13-today__title{margin-top:14rpx;font-weight:400}.v13-today__duration{margin-top:24rpx;color:#163348}.v13-today__reference{line-height:1.6;color:#526b7c}.v13-today__button{width:100%;justify-content:center;background:#d5e7f3;border-radius:28rpx;margin-top:24rpx}.v2-card-score{display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:8rpx 24rpx;border-top:1rpx solid #dbe5eb;margin-top:26rpx;padding-top:22rpx;line-height:1.8}.v13-today__content{padding-top:20rpx}.v2-detail__content{padding:38rpx 46rpx}.v2-score{margin:36rpx 0;color:#386d88}.v2-score text{margin-left:12rpx}.v2-note{background:white;border-radius:28rpx;padding:28rpx;margin:28rpx 0;line-height:1.8;color:#526b7c}.v2-primary{background:#d5e7f3;color:#163348;border-radius:28rpx;margin:36rpx 0;min-height:44px}.v2-primary::after{border:0}.v2-next-title{margin:48rpx 0 32rpx;line-height:1.6}
</style>

<style scoped>.v2-connection{flex-wrap:wrap;row-gap:8rpx}.v2-connection__battery{padding:6rpx 16rpx;border-radius:20rpx;background:#d5e7f3;color:#163348;font-variant-numeric:tabular-nums}</style>

<style scoped>.v2-next-title{font-weight:400}.v2-detail .v2-primary{line-height:1.8;padding:22rpx 28rpx;white-space:normal;font-size:var(--v2-body-size,32rpx)}</style>

<style scoped>.v13-today__more{width:100%;text-align:left;background:transparent;border-radius:0;color:#225b83;font-size:var(--v2-caption-size,26rpx);line-height:1.8;min-height:44px;padding:16rpx 0;margin:18rpx 0}.v13-today__more::after{border:0}</style>

<style scoped>.v2-detail .v13-heading{font-weight:400}.v2-note.feeling-quote{background:transparent;border-radius:0;border-left:3rpx solid #bdced9;padding:0 0 0 24rpx}</style>

<style scoped>.v13-today__date,.v13-today__reference,.v2-connection,.v2-card-score,.v2-score text{font-size:var(--v2-caption-size,26rpx)}.v13-today__title,.v13-today__body-title,.v13-today__button,.v13-today__feelings button,.v13-today__clear,.v2-note,.v2-primary{font-size:var(--v2-body-size,32rpx)}.v13-today__duration{display:flex;align-items:baseline;flex-wrap:wrap;gap:0 16rpx;font-size:calc(116rpx * var(--v2-text-scale,1))}.v13-today__duration-part{display:inline-flex;align-items:baseline;white-space:nowrap}.v13-today__unit{font-size:var(--v2-caption-size,26rpx)}.v13-today__duration--empty{font-size:var(--v2-heading-size,44rpx);overflow-wrap:anywhere}.v13-today__button,.v13-today__feelings button,.v13-today__clear,.v2-primary{box-sizing:border-box;max-width:100%;white-space:normal;line-height:1.7;padding-top:18rpx;padding-bottom:18rpx}.v13-today__button{height:auto}.v2-score{display:flex;align-items:baseline;flex-wrap:wrap;font-size:calc(130rpx * var(--v2-text-scale,1));overflow-wrap:anywhere}
</style>
