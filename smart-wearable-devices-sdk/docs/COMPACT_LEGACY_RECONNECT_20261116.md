# Compact legacy broadcast reconnect compatibility

Target: WeChat Mini Program frontend, E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk.

The manual scan compatibility pair was runtime-only. After process restart, strict bound-device scanning rejected the same compact advertisement because the two legacy parsers returned different identities. Reconnect also used the raw parser identity as the stable cache key.

Bound reconnect now reconstructs the runtime pair only from a fresh exact 9-byte 10FF advertisement. Its two exact six-byte windows must respectively match the platform deviceId/raw parser result and the bound MAC/explicit scan identity. Conflicting protocols are rejected before reconstruction. No suffix matching, saved alias trust, binding replacement or firmware MAC correction is introduced. Other advertisement layouts retain existing matching behavior.

The resolved trusted stable identity is retained through reconnect cache preparation, while BLE uses the scanned platform deviceId. The existing connection-ready business compatibility check consumes the reconstructed pair. Diagnostic event: reconnect-compact-scan-identity-restored.

Validation: node tests/compact-scan-reconnect.test.mjs passed (fresh reconstruction after module restart; stale/future/missing scans, other IDs/MACs, different headers and lengths rejected). npm run build:mp-weixin passed. Artifact verification failed: current workspace main package 2,340,419 bytes exceeds 2,097,152 limit. Not uploaded or verified on a physical ring.
