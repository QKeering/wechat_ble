export function validCalendarDate(value:string):boolean{
 if(!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
 const date=new Date(`${value}T12:00:00Z`);
 return Number.isFinite(date.getTime())&&date.toISOString().slice(0,10)===value;
}
export function moveCalendarMonth(month:string,offset:number):string{
 if(!validCalendarDate(`${month}-01`))return '';
 const date=new Date(`${month}-01T12:00:00Z`);date.setUTCMonth(date.getUTCMonth()+offset);
 return date.toISOString().slice(0,7);
}
export function calendarCells(month:string):string[]{
 if(!validCalendarDate(`${month}-01`))return [];
 const date=new Date(`${month}-01T12:00:00Z`),leading=(date.getUTCDay()+6)%7,result=Array(leading).fill('');
 while(date.toISOString().slice(0,7)===month){result.push(date.toISOString().slice(0,10));date.setUTCDate(date.getUTCDate()+1);}
 while(result.length%7)result.push('');
 return result;
}
