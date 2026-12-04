/**
 * esbuild 打包的 verify 脚本没有 uni 运行时，但 vendor（qkeer-v2）在模块加载阶段
 * 就会读取 `uni.getSystemInfoSync()`。必须在被测模块之前导入本文件，先注入最小桩。
 */
const runtime = globalThis as any;

if (!runtime.uni) {
  const noop = () => undefined;
  runtime.uni = {
    getSystemInfoSync: () => ({
      platform: 'android',
      system: 'node-test',
      model: 'node-test',
      SDKVersion: '0.0.0'
    }),
    onBLEConnectionStateChange: noop,
    offBLEConnectionStateChange: noop,
    onBluetoothDeviceFound: noop,
    offBluetoothDeviceFound: noop,
    onBluetoothAdapterStateChange: noop,
    offBluetoothAdapterStateChange: noop
  };
}
