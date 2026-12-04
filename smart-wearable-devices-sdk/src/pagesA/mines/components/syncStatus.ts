export function syncStatus(matched:boolean,connected:unknown,history:unknown,upload:unknown){
 if(!matched)return {failed:false,connection:'尚未核对当前设备',reading:'尚未确认',uploading:'尚未确认'};
 const reading=history==='failed'?'读取失败':history==='success'||history==='completed'?'本机读取已结束':history==='filtered'?'本次范围没有返回记录':typeof history==='string'&&['pending','requested','ready','file_list','uploading','last_package'].includes(history)?'正在读取':'尚未确认';
 const uploading=upload==='failed'?'上传失败':upload==='uploading'?'正在上传':upload==='success'?'本机上传已结束，云端处理待核对':'尚未确认';
 return {failed:history==='failed'||upload==='failed',connection:connected===true?'已连接':connected===false?'当前未连接':'连接状态尚未确认',reading,uploading};
}
