export function validReminderState(value:any,planId:string):boolean{
 if(!value||value.planId!==planId||!Number.isInteger(value.version)||value.version<0||!Number.isInteger(value.planVersion)||value.planVersion<1||!['not_requested','none','invalidated','cancelled'].includes(value.choice))return false;
 if(!['permission','sending','delivery','providerState'].every(key=>typeof value[key]==='string'&&value[key].trim()))return false;
 if(value.savedPlanVersion!==null&&(!Number.isInteger(value.savedPlanVersion)||value.savedPlanVersion<1))return false;
 if(value.choice==='none'&&(value.version<1||value.savedPlanVersion!==value.planVersion))return false;
 return true;
}
