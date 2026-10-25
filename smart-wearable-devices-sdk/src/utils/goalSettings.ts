export const USER_GOAL_UPDATED_EVENT = 'user-goal-updated';

/** Same field precedence and legacy minute storage as the goal settings page. */
export const getSleepGoalMinutes = (response: any): number | null => {
  const first = response?.data ?? response?.result ?? response;
  const data = first?.goalInfo ?? first?.userGoal ?? first?.data ?? first?.result ?? first ?? {};
  for (const key of ['sleepHour', 'sleep', 'sleepTarget', 'sleepHours', 'targetSleepHours']) {
    const value = data[key];
    if (value == null || String(value).trim() === '') continue;
    const n = Number(value);
    if (Number.isFinite(n) && n > 0) return Math.round(n > 24 ? n : n * 60);
  }
  for (const key of ['sleepDuration', 'sleepDurationTarget', 'targetSleepMinutes']) {
    const n = Number(data[key]);
    if (Number.isFinite(n) && n > 0) return Math.round(n);
  }
  return null;
};

export interface UserGoalUpdatedPayload {
  sleep: number;
  sleepHour: number;
  step: number;
  calorie: number;
  motionTime: number;
  acquisitionCycle: number;
}
