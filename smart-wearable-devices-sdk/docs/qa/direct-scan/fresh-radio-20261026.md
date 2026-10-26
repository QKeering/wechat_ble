# QR binding fresh scan fix — 2026-10-26

Product: WeChat Mini Program frontend
Directory: E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk

## Cause and correction

The direct QR page could select a preserved device before its new scan began. A failed first attempt also consumed the page-wide one-shot flag, so subsequent advertisements did not trigger another attempt.

Automatic connection now requires an onBluetoothDeviceFound event in the current scan round plus current normalized device metadata. Polling a cached device list is insufficient. Recoverable connection errors restart scanning after 1500 ms and wait for new radio evidence, with at most three attempts. Permission and binding business failures keep their explicit handling. Unload clears page timers and only this page's native listener. SDK MAC verification remains unchanged.

## Verification

- verify-direct-scan-gate.mjs: passed.
- verify-direct-scan-page.mjs: passed against the compiled actual page setup, including cache rejection, retry, duplicate suppression, unload, reentry after unbinding, retry limit and permission failures.
- npm run type-check: passed.
- npm run build:mp-weixin: passed.
- verify-mp-weixin-artifact.mjs: passed, raw main source 2,073,921 bytes, 23,231 bytes headroom. This does not verify WeChat upload package size.
- verify-ble-connection-diagnostic.mjs: passed.

Physical ring regression and WeChat preview/upload have not been performed for this fix. No backend deployment or experience-version update is included.
