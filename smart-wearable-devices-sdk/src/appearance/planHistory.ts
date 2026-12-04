import type {SmallPlan} from '@/api/smallPlans';
export type PlanHistoryFilter='all'|'today'|'upcoming'|'history'|'stopped'|'cancelled'|'done'|'skipped';
export function planInHistory(plan:SmallPlan,filter:PlanHistoryFilter,now=Date.now()){
 if(filter==='done'||filter==='skipped')return plan.executionStatus===filter;
 if(filter==='cancelled')return plan.state==='cancelled';if(filter==='all')return true;if(filter==='stopped')return plan.state==='stopped';
 const time=Date.parse(plan.scheduledAt);if(!Number.isFinite(time))return false;
 if(filter==='today'){const date=(n:number)=>{const d=new Date(n);return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;};return date(time)===date(now);}
 return filter==='upcoming'?plan.state==='active'&&time>=now:filter==='history'?time<now:false;
}
