<script setup lang="ts">
import { ref } from 'vue';
import UniCalendar from '@/uni_modules/uni-calendar/components/uni-calendar/uni-calendar.vue';
import { calendarIndex } from '@/pagesA/mines/components/calendarIndex';
import { moveCalendarMonth } from '@/pagesA/mines/components/historyCalendar';
import { useUserStore } from '@/stores/user';

defineOptions({ inheritAttrs: false });
const emit = defineEmits(['confirm', 'change', 'close', 'monthSwitch']);
const calendar = ref<any>(null);
const user = useUserStore();
const markedDates = ref<any[]>([]);
let requestVersion = 0;

async function loadDates(year: number | string, month: number | string) {
  const version = ++requestVersion;
  const token = user.token;
  const userId = user.userInfo?.id;
  markedDates.value = [];
  const current = `${year}-${String(month).padStart(2, '0')}`;
  const now = new Date();
  const todayMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
  // Include visible days from adjacent months, without blocking date selection.
  const months = [-1, 0, 1].map(offset => moveCalendarMonth(current, offset))
    .filter(value => value && value <= todayMonth);
  const results = await Promise.allSettled(months.map(calendarIndex));
  if (version !== requestVersion || token !== user.token || userId !== user.userInfo?.id) return;
  markedDates.value = results.flatMap(result => result.status === 'fulfilled'
    ? Object.entries(result.value).filter(([, state]) => state !== 'not_indexed')
      .map(([date]) => ({ date, data: { recordDate: true } }))
    : []);
}

function open() {
  markedDates.value = [];
  calendar.value?.open();
  const shown = calendar.value?.nowDate;
  const now = new Date();
  void loadDates(shown?.year || now.getFullYear(), shown?.month || now.getMonth() + 1);
}

function monthSwitch(value: { year: number; month: number }) {
  void loadDates(value.year, value.month);
  emit('monthSwitch', value);
}

function confirmDate(value: any) {
  ++requestVersion;
  emit('confirm', value);
}

function close() {
  ++requestVersion;
  markedDates.value = [];
  calendar.value?.close();
}
defineExpose({ open, close });
</script>

<template>
  <UniCalendar ref="calendar" v-bind="$attrs" :direct-select="true"
    :selected="markedDates" @monthSwitch="monthSwitch" @confirm="confirmDate"
    @change="emit('change', $event)" @close="emit('close', $event)" />
</template>
