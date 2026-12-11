<script setup lang="ts">
import { useDisplayPreferences } from './displayPreferences';
const { displayStyle,motionClass}=useDisplayPreferences();
const { t } = useI18n();
import { computed, onMounted, ref, watch } from 'vue';
import { durationText, durationParts } from './preferences';
import { clock, reviewSummary, reviewDates } from './sleepReview';
import { useSleepReview } from './useSleepReview';
import { useI18n } from '@/i18n';
const props = defineProps<{ date: string }>();
const emit = defineEmits<{ (event: 'select', date: string): void }>();
const days=ref<7|30>(7);
const selectRange=(value:number)=>{if(value!==7&&value!==30)return;days.value=value;if(!reviewDates(props.date,value).includes(selectedDate.value))selectedDate.value=props.date;};
const { rows, loading, error, load } = useSleepReview(() => props.date,()=>days.value);
const summary=computed(()=>reviewSummary(rows.value));
const average=computed(()=>summary.value.minutes==null?null:{minutes:summary.value.minutes,count:summary.value.count});

const averageParts=computed(()=>durationParts(average.value?.minutes));
const selectedDate = ref(props.date);
watch(() => props.date, value => selectedDate.value = value);
const selected = computed(() => rows.value.find(row => row.date === selectedDate.value));
const scale = computed(() => Math.ceil(Math.max(540, ...rows.value.map(row => row.minutes || 0)) / 60) * 60);
const sourceOpen = ref(false);
onMounted(load);
defineExpose({ refresh: load });
</script>

<template>
 <view :style="displayStyle" :class="motionClass" class="v13-page v13-review"><text class="v13-copy">{{ reviewDates(date,days)[0] }} — {{ date }} · {{ t('近{days}晚', { days }) }}</text>
 <view class="range-choices" role="radiogroup" :aria-label="t('睡眠回顾范围')"><button v-for="count in [7,30]" :key="count" role="radio" :aria-checked="days===count" :class="{chosen:days===count}" @tap="selectRange(count)">{{ t('近{days}晚', { days: count }) }}</button></view><view v-if="average" class="v13-review__average"><text class="v13-copy">{{ t('已读取时长的平均值') }}</text><view v-if="averageParts" class="v13-review__number"><text>{{averageParts.hours}}</text><text class="duration-unit">{{ t('小时') }}</text><text>{{averageParts.minutes}}</text><text class="duration-unit">{{ t('分') }}</text></view><text class="v13-copy">{{ t('{count}晚有可用时长 · 戒指估计', { count: average.count }) }}</text></view>
 <text v-if="!average&&!loading" class="v13-copy">{{ t('暂无可计算平均时长') }}</text><text v-if="rows.length" class="v13-copy">{{ t('{missing}晚暂无时长 · {failed}晚暂未读取 · {review}晚记录待核对', { missing: summary.missing, failed: summary.failed, review: summary.review }) }}</text><text v-if="error" class="v13-review__retry" role="button" @tap="load">{{ error }}</text><text v-if="loading" class="v13-review__loading">{{ t('正在读取睡眠记录…') }}</text>
 <template v-else><view class="v2-chart-label"><text>{{ t('睡眠时长 / 小时') }}</text><text>{{ t('同一纵轴 · 最高{hours}小时', { hours: Math.ceil(scale / 60) }) }}</text></view><scroll-view :scroll-x="days===30" class="v2-chart-scroll"><view :class="['v2-bars',{'v2-bars--long':days===30}]" :style="days===30?{width:`${rows.length*122}rpx`}:{}"><button v-for="row in rows" :key="row.date" :class="['v2-column',{chosen:selectedDate===row.date}]" :aria-pressed="selectedDate===row.date" :aria-label="`${row.date} ${row.failed?t('加载失败'):row.suspicious?t('记录待核对'):durationText(row.minutes)}`" @tap="selectedDate=row.date"><view class="v2-column-track"><view v-if="row.minutes != null&&!row.failed&&!row.suspicious" class="v2-bar" :style="{height:`${row.minutes / scale * 100}%`}"/><text v-else class="v2-missing">{{ row.failed?t('失败'):row.suspicious?t('待核'):t('暂无') }}</text></view><text>{{ days===30?`${Number(row.date.slice(5,7))}/`:"" }}{{ Number(row.date.slice(8)) }}</text></button></view></scroll-view>
 <text v-if="days===30" class="v13-copy">{{ t('横向浏览所选30晚；记录区间可进入所选夜晚查看。') }}</text><view class="v2-selected"><text class="v13-copy">{{ t('已选 {date}', { date: selectedDate }) }}</text><text class="v2-selected-value">{{ selected?.failed ? t('暂未读取，请重试') : selected?.suspicious ? t('记录待核对，未参与平均') : durationText(selected?.minutes) }}</text><text v-if="clock(selected?.start) && clock(selected?.end)" class="v13-copy">{{ t('记录区间 {start} — {end}，不等于全部睡着。', { start: clock(selected?.start), end: clock(selected?.end) }) }}</text><button class="v2-review-primary" @tap="emit('select',selectedDate)">{{ t('查看所选这晚 →') }}</button></view>
 <view class="v13-row" @tap="sourceOpen=!sourceOpen"><text>{{ t('来源与统计口径') }}</text><text>{{ sourceOpen?t('收起'):t('展开') }}</text></view><text v-if="sourceOpen" class="v13-copy">{{ t('平均值只计算已读取且通过当前时长检查的记录；缺失、读取失败和待核对记录不填0，不参与平均。尚未提供完整的逐晚信号质量标记。横轴为记录日期，全部柱形使用同一时长轴。这段回顾不等于个人历史基线或风险评分。') }}</text></template></view>
</template>
<style scoped>
.v13-review{min-height:0;padding:28rpx 0;background:transparent}.v13-review__average{font-size:var(--v2-body-size,32rpx)}.v13-review__number{margin-top:12rpx}.v13-review__loading{padding:64rpx 28rpx;background:#e7f1f6;border-radius:24rpx;font-size:var(--v2-caption-size,26rpx)}.v13-review__retry{display:flex;align-items:center;min-height:44px;color:#225b83;font-size:var(--v2-caption-size,26rpx)}
.v2-chart-label{display:flex;justify-content:space-between;gap:16rpx;flex-wrap:wrap;font-size:var(--v2-caption-size,26rpx);color:#526b7c;margin:24rpx 0}.v2-bars{display:flex;gap:12rpx;align-items:stretch;padding-top:20rpx;border-bottom:1rpx solid #dce5eb}.v2-column{flex:1;padding:0;margin:0;min-width:0;background:transparent;color:#526b7c;font-size:var(--v2-caption-size,26rpx);border-radius:0}.v2-column::after{border:0}.v2-column-track{height:280rpx;display:flex;align-items:flex-end;justify-content:center;border-bottom:1rpx solid #dce5eb}.v2-bar{width:68%;background:#b9ced9;border-radius:10rpx 10rpx 0 0;min-height:2rpx}.chosen .v2-bar{background:#225b83}.v2-missing{font-size:var(--v2-caption-size,26rpx)}.v2-selected{margin:26rpx 0}.v2-selected-value{display:block;font-size:var(--v2-body-size,32rpx);margin:18rpx 0}.v2-review-primary{background:#d5e7f3;color:#163348;font-size:var(--v2-body-size,32rpx);border-radius:26rpx;margin:32rpx 0;min-height:44px}.v2-review-primary::after{border:0}
.range-choices{display:flex;flex-wrap:wrap;gap:20rpx;margin:24rpx 0}.range-choices button{background:transparent;color:#225b83;font-size:var(--v2-body-size,32rpx);line-height:1.7;padding:18rpx 24rpx;min-height:44px;margin:0}.range-choices button.chosen{background:#d5e7f3;border-radius:22rpx}.range-choices button::after{border:0}.v2-chart-scroll{width:100%;white-space:nowrap}.v2-bars--long .v2-column{flex:none;width:110rpx;min-width:44px;white-space:normal}</style>

<style scoped>.v13-review__number{display:flex;align-items:baseline;flex-wrap:wrap;gap:0 8rpx;font-size:var(--v2-data-size,104rpx);font-weight:400;font-variant-numeric:tabular-nums;line-height:1.4;color:#386d88;margin:28rpx 0}.v13-review__number .duration-unit{font-size:var(--v2-caption-size,26rpx);color:#526b7c;margin-right:12rpx}.v13-review__average{padding:0 0 30rpx}.v2-review-primary{white-space:normal;height:auto;line-height:1.8;padding:22rpx 28rpx}</style>
