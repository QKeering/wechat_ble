export function validDiaryDate(value:unknown,today:string):value is string{
 if(typeof value!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(value)||value>today||Number(value.slice(0,4))<1)return false;
 const day=new Date(`${value}T12:00:00`);
 return Number.isFinite(day.getTime())&&day.getFullYear()===Number(value.slice(0,4))&&day.getMonth()+1===Number(value.slice(5,7))&&day.getDate()===Number(value.slice(8));
}
export const diaryEntryDate=(value:unknown,today:string)=>validDiaryDate(value,today)?value:today;
