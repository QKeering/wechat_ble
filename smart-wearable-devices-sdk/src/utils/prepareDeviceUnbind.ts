// Binding removal must not depend on an unavailable BLE device acknowledging.
export async function prepareDeviceUnbind(disconnect:()=>Promise<unknown>, stopScan:()=>Promise<unknown>, report:(reason:string)=>void, timeoutMs=2000) {
  let timer:ReturnType<typeof setTimeout>|undefined;
  const attempt=async(task:()=>Promise<unknown>,name:string)=>{try{await task();}catch(_){report(name+'-failed');}};
  const cleanup=Promise.all([attempt(disconnect,'disconnect'),attempt(stopScan,'stop-scan')]);
  try {await Promise.race([cleanup,new Promise<void>(resolve=>{timer=setTimeout(()=>{report('ble-cleanup-timeout');resolve();},timeoutMs);})]);}
  finally {if(timer)clearTimeout(timer);}
}
