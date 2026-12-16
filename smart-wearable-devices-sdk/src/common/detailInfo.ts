type DetailInfoItem = {
  id: string;
  title: string;
  detail: string;
};

const DETAIL_INFO: DetailInfoItem[] = [
  {
    id: 'mind_body_balance',
    title: '身心平衡',
    detail: '依据可用的睡眠和活动等记录提供日常回顾。此评分不用于判断健康状况，缺少记录时请检查佩戴和同步情况。\n\n使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。'
  },
  {
    id: 'blood_oxygen_saturation',
    title: '血氧饱和度',
    detail: '这里显示戒指提供的血氧饱和度估算记录。手部活动、佩戴松动等会影响结果。请勿依据读数自行判断是否缺氧。\n\n使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。'
  },
  {
    id: 'vital_signs_status',
    title: '生命体征',
    detail: '用于回顾所选日期的戒指记录。缺少数据可能与佩戴、采集或同步有关。这里不评估健康风险。\n\n使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。'
  },
  {
    id: 'stress',
    title: '压力',
    detail:
      '压力指标主要结合心率和心率变异性（HRV）进行估算，用于反映当前处于放松、正常、中等压力或高压力的状态。\n\n压力分数通常为 1-100，数值越高代表压力越高。运动、佩戴不稳或数据不足时，压力结果可能不会展示。'
  },
  {
    id: 'sleep_skin_temperature',
    title: '睡眠皮肤温度',
    detail: '这里显示戒指所在手指的皮肤温度记录。室温、接触情况等会影响读数，不能用于判断是否发热。\n\n使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。'
  },
  {
    id: 'sleep_efficiency',
    title: '睡眠效率',
    detail: '睡眠效率表示实际睡眠时长占卧床时长的比例。\n\n睡眠效率越高，通常代表入睡和夜间维持睡眠的情况越好。如果戒指佩戴松动或夜间摘下，睡眠效率可能偏低或缺失。'
  },
  {
    id: 'heart_rate_variability',
    title: '心率变异性',
    detail: '心率变异性（HRV）描述相邻心搏间隔的变化，单位为毫秒。不同采集和计算方式的结果不宜直接比较。\n\n使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。'
  },
  {
    id: 'heart_rate',
    title: '心率',
    detail: '这里显示戒指提供的每分钟心搏次数记录。活动和佩戴情况会影响读数。\n\n使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。'
  },
  {
    id: 'sleep_movement',
    title: '睡眠体动',
    detail: '睡眠体动用于展示睡眠期间手部或身体活动的变化情况，可辅助判断夜间睡眠是否平稳。\n\n体动较多可能表示睡眠受到干扰，也可能来自戒指松动或短暂醒来。'
  },
  {
    id: 'sleep_stages',
    title: '睡眠分期',
    detail: '睡眠分期会将睡眠过程划分为清醒、浅睡、深睡和快速眼动睡眠等阶段。\n\n不同阶段对恢复、记忆和精力都有不同作用。睡眠分期需要连续佩戴采集，数据不足时可能展示不完整。'
  },
  {
    id: 'sleep_score',
    title: '睡眠评分',
    detail: '睡眠评分用于回顾个人睡眠记录。它受佩戴和记录完整性影响，不能用于判断是否有睡眠障碍。\n\n使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。'
  },
  {
    id: 'time_in_bed',
    title: '卧床时长',
    detail: '卧床时长表示从上床到起床之间的总时间，包括实际睡眠和清醒时间。\n\n它可以帮助判断入睡效率和夜间清醒情况。'
  },
  {
    id: 'sleep_duration',
    title: '睡眠时长',
    detail: '睡眠时长表示实际处于睡眠状态的时间，不包含卧床期间的清醒时间。\n\n如果夜间佩戴中断，睡眠时长可能会低于实际感受。'
  },
  {
    id: 'activity',
    title: '活动',
    detail: '活动指标用于评估当天活动量和运动对身体状态的影响，通常与步数、活动时长、活动强度和消耗有关。\n\n保持规律活动有助于提升长期健康水平。'
  },
  {
    id: 'daily_activity_intensity',
    title: '全天活动强度',
    detail: '全天活动强度会根据活动量将一天中的运动状态划分为不同强度等级。\n\n该指标可以帮助观察一天中活动是否集中、是否久坐，以及中高强度活动是否足够。'
  },
  {
    id: 'standing_time',
    title: '站立时长',
    detail: '站立时长用于估算当天站立和轻度活动的时间。\n\n长时间久坐时，建议定时起身活动，帮助改善循环和代谢状态。'
  },
  {
    id: 'daily_calories',
    title: '全天热量',
    detail: '全天热量表示一天内身体消耗的总能量，单位为千卡，通常包含基础代谢消耗和活动消耗。\n\n该指标会受到年龄、性别、身高、体重和活动强度影响。'
  },
  {
    id: 'lifestyle_score',
    title: '生活习惯评分',
    detail: '生活习惯评分用于综合评估睡眠节律、睡前准备、活动强度、久坐风险和运动规律性等日常行为。\n\n分数越高，代表当前生活节奏越接近稳定、健康的状态。'
  },
  {
    id: 'total_sleep_duration',
    title: '总睡眠时长',
    detail: '总睡眠时长表示一天内所有有效睡眠记录的合计时间。\n\n左侧通常展示实际睡眠时长，右侧展示睡眠目标，用于判断当天睡眠是否达标。'
  }
];

function getDetailInfo(id: string) {
  const matched = DETAIL_INFO.find((item) => item.id === id);
  return matched ? { ...matched } : { id: '', title: '', detail: '暂无数据' };
}

export { getDetailInfo };
