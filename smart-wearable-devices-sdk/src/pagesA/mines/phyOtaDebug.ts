import RingOTAManager, { RING_OTA_UUIDS } from '@/sdk/ring-ota/manager';

export const PHY_APP_SERVICE = '0000FF01-0000-1000-8000-00805F9B34FB';
export const PHY_APP_COMMAND = '0000FF02-0000-1000-8000-00805F9B34FB';
export const PHY_SLB_SERVICE = '0000FEB3-0000-1000-8000-00805F9B34FB';
const canonical = (value: string) => value.toUpperCase();
type Service = { uuid: string; characteristics: Array<{ uuid: string; properties: Record<string, boolean> }> };

export function inspectPhyOtaServices(services: Service[], mtu?: number) {
  const find = (id: string) => services.find(s => canonical(s.uuid) === id);
  const boot = find(RING_OTA_UUIDS.service), app = find(PHY_APP_SERVICE), slb = find(PHY_SLB_SERVICE);
  const issues: string[] = [];
  const mode = [boot, app, slb].filter(Boolean).length > 1 ? 'conflict' : boot ? 'single-bank-ota' : app ? 'single-bank-app' : slb ? 'slb' : 'unknown';
  const has = (s: Service | undefined, id: string, prop: string) => Boolean(s?.characteristics.find(c => canonical(c.uuid) === id)?.properties[prop]);
  if (mode === 'conflict') issues.push('服务组合冲突，不允许根据广播名猜测 OTA 类型');
  if (mode === 'unknown') issues.push('未发现文档中的 OTA 服务；不代表设备不支持 OTA，需确认应用态入口');
  if (mode === 'slb') issues.push('当前是 SLB，不能使用现有 Single Bank HEX 升级器');
  if (app && !has(app, PHY_APP_COMMAND, 'write')) issues.push('FF02 缺少有响应写属性');
  if (boot) {
    if (!has(boot, RING_OTA_UUIDS.command, 'write')) issues.push('5833FF02 缺少有响应写属性');
    if (!has(boot, RING_OTA_UUIDS.notify, 'notify')) issues.push('5833FF03 缺少 Notify 属性');
    if (!has(boot, RING_OTA_UUIDS.data, 'writeNoResponse')) issues.push('5833FF04 缺少无响应写属性');
  }
  const validMtu = Number.isInteger(mtu) && Number(mtu) >= 23 && Number(mtu) <= 517;
  if (!validMtu) issues.push('实际 MTU 未读回，不能把请求值当作协商结果');
  else if (Number(mtu) - 3 < 237) issues.push(`实际 ATT 负载上限 ${Number(mtu) - 3} 字节，小于现有固定分包 237 字节`);
  return { mode, actualMtu: validMtu ? mtu : null, attPayloadLimit: validMtu ? Number(mtu) - 3 : null,
    legacyChunkSize: 237, services, issues, notifyVerified: false, upgradeVerified: false,
    conclusion: issues.length ? '发现阻断项或待确认项，禁止据此试刷' : '服务属性和 MTU 检查通过；通知、固件目标和升级完成仍未验证' };
}

export function inspectPhyHex(name: string, content: string) {
  const issues: string[] = [];
  if (!/\.(hex|hex16)$/i.test(name)) issues.push('仅校验未加密 .hex/.hex16；BIN、RES 和加密包不能套用此流程');
  if (content.length > 4 * 1024 * 1024) throw new Error('文件超过本测试 4 MiB 上限');
  let base = 0, eof = false, bytes = 0, expectedAddress: number | null = null;
  const ranges: Array<{ start: number; end: number }> = [];
  const lines = content.replace(/^\uFEFF/, '').split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i], label = `第 ${i + 1} 行`;
    if (eof) { issues.push(`${label}：EOF 后还有记录`); break; }
    if (!/^:(?:[0-9a-f]{2})+$/i.test(line)) { issues.push(`${label}：不是合法 Intel HEX`); break; }
    const data = (line.slice(1).match(/../g) || []).map(s => parseInt(s, 16));
    if (data.length !== data[0] + 5 || data.length < 5) { issues.push(`${label}：长度不符`); break; }
    if ((data.reduce((sum, b) => sum + b, 0) & 255) !== 0) { issues.push(`${label}：行校验和错误`); break; }
    const size = data[0], address = data[1] * 256 + data[2], type = data[3];
    if (type === 4 || type === 2) {
      if (size !== 2 || address !== 0) { issues.push(`${label}：扩展地址格式错误`); break; }
      if (type === 2) issues.push(`${label}：02 段地址需左移4位，现有升级器左移16位；不兼容`);
      base = (data[4] * 256 + data[5]) * (type === 4 ? 65536 : 16);
      expectedAddress = null;
    } else if (type === 0) {
      const start = base + address, end = start + size;
      if (address + size > 65536) issues.push(`${label}：数据跨越64K地址边界`);
      if (expectedAddress !== null && expectedAddress !== start) issues.push(`${label}：地址不连续，现有解析器会直接拼接数据`);
      if (size) ranges.push({ start, end });
      expectedAddress = end; bytes += size;
    } else if (type === 1) {
      if (size !== 0 || address !== 0) issues.push(`${label}：EOF 格式错误`);
      eof = true;
    } else if (type === 3 || type === 5) {
      if (size !== 4 || address !== 0) issues.push(`${label}：启动地址格式错误`);
      issues.push(`${label}：现有升级器忽略启动地址，需厂家确认`);
    } else issues.push(`${label}：不支持的记录类型 ${type}`);
    if (issues.length >= 20) break;
  }
  if (!eof) issues.push('缺少 EOF 结束记录');
  if (!bytes) issues.push('无有效固件数据');
  ranges.sort((a, b) => a.start - b.start);
  if (ranges.some((r, i) => i > 0 && r.start < ranges[i - 1].end)) issues.push('数据地址重叠');
  const manager = new RingOTAManager();
  const partitions = issues.length ? [] : manager.parseHexFile(content);
  if (!issues.length && partitions.reduce((sum, p) => sum + p.data.length, 0) !== bytes) issues.push('现有升级器解析丢失数据，不能升级');
  if (partitions.length > 255) issues.push('分区数量超过单字节范围');
  return { fileName: name, lineCount: lines.length, dataBytes: bytes, issues,
    partitions: partitions.map(p => ({ runAddress: `0x${(p.baseAddr + p.offset).toString(16)}`, bytes: p.data.length, crc16: manager.calculateCRC16ByLines(p.rawLines) })),
    targetVerified: false, upgradeVerified: false,
    conclusion: issues.length ? '文件校验未通过，禁止试刷' : '文件结构与现有解析器一致；仍须厂家确认目标型号、分区地址及版本，未刷写' };
}

// Only callback-based read APIs are exposed. No writes, MTU requests, notify changes or reconnects.
export function createPhyReadOnlyCheck(deps: { api: any; snapshot: () => any; acquire: () => () => void }) {
  let stopCurrent: (() => void) | null = null;
  return {
    stop() { stopCurrent?.(); },
    async run() {
      if (stopCurrent) throw new Error('OTA 检查正在进行');
      const target = deps.snapshot();
      if (target.resolvedProtocol !== 'rw' || target.adapterProtocol !== 'rw') throw new Error('仅允许 RW 设备测试，不操作 L19');
      if (!target.connected || !target.deviceId) throw new Error('请先连接 RW 设备');
      const release = deps.acquire();
      let stopped = false;
      const pending = new Set<(error: Error) => void>();
      const stop = () => { stopped = true; for (const reject of pending) reject(new Error('检查已停止/页面已离开')); };
      stopCurrent = stop;
      const deadline = setTimeout(stop, 30000);
      const active = () => {
        const now = deps.snapshot();
        if (stopped || !now.connected || now.deviceId !== target.deviceId || now.adapterProtocol !== 'rw' || now.resolvedProtocol !== 'rw') throw new Error('设备已断开或切换，停止检查');
      };
      const read = (method: string, args: any): Promise<any> => new Promise((resolve, reject) => {
        let done = false;
        const finish = (err?: Error, value?: any) => { if (done) return; done = true; clearTimeout(timer); pending.delete(cancel); err ? reject(err) : resolve(value); };
        const cancel = (err: Error) => finish(err);
        const timer = setTimeout(() => finish(new Error(`${method} 超时`)), 5000);
        pending.add(cancel);
        try {
          active();
          if (typeof deps.api[method] !== 'function') throw new Error(`${method} 不可用`);
          deps.api[method]({ ...args, success: (value: any) => { try { active(); finish(undefined, value); } catch (e) { finish(e as Error); } }, fail: (e: any) => finish(new Error(e.errMsg || `${method} 失败`)) });
        } catch (e) { finish(e as Error); }
      });
      try {
        const connected = await read('getConnectedBluetoothDevices', { services: [] });
        if (!connected.devices?.some((d: any) => d.deviceId === target.deviceId)) throw new Error('系统连接列表中未发现目标设备');
        const result = await read('getBLEDeviceServices', { deviceId: target.deviceId });
        const services: Service[] = [];
        for (const service of result.services || []) {
          const id = canonical(service.uuid);
          let characteristics: Service['characteristics'] = [];
          if ([RING_OTA_UUIDS.service, PHY_APP_SERVICE, PHY_SLB_SERVICE].includes(id)) {
            const res = await read('getBLEDeviceCharacteristics', { deviceId: target.deviceId, serviceId: service.uuid });
            characteristics = res.characteristics || [];
          }
          services.push({ uuid: service.uuid, characteristics });
        }
        let mtu: number | undefined, mtuError = '';
        try { mtu = (await read('getBLEMTU', { deviceId: target.deviceId, writeType: 'writeNoResponse' })).mtu; }
        catch (e) { active(); mtuError = String(e); }
        active();
        return { target, checkedAt: new Date().toISOString(), ...inspectPhyOtaServices(services, mtu), mtuError };
      } finally { clearTimeout(deadline); stop(); stopCurrent = null; release(); }
    }
  };
}
