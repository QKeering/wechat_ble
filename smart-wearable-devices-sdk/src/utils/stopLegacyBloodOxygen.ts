// 9.4.x firmware: exact four-byte request and echo; no payload byte.
export const stopLegacyBloodOxygen = (sdk: any, deviceId: string, timeoutMs = 5000) => new Promise<void>((resolve, reject) => {
  const frame = new Uint8Array([0, Math.floor(Math.random()*256), 0x32, 0x06]);
  let settled = false;
  let unsubscribe = () => {};
  const finish = (error?: Error) => {
    if (settled) return;
    settled = true; clearTimeout(timer); unsubscribe();
    error ? reject(error) : resolve();
  };
  const timer = setTimeout(() => finish(new Error('停止指令未获设备确认，设备可能仍在采集，请等待本轮结束')), timeoutMs);
  unsubscribe = sdk.subscribeRawNotifications((packet: any) => {
    if (packet.protocol !== 'legacy' || packet.deviceId !== deviceId) return;
    const raw = packet.raw;
    if (raw?.length === 4 && frame.every((v,i) => raw[i] === v)) finish();
  });
  Promise.resolve().then(() => sdk.sendBytes(frame, 'blood-oxygen/stop-9.4')).catch(() => finish(new Error('停止指令发送失败，设备可能仍在采集')));
});
