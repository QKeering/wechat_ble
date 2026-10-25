// Small shared registry avoids importing the BLE controller from the user store.
// No controller exists on a fresh login: there is no device session to disconnect.
let disconnectCurrentRing: (() => Promise<unknown>) | undefined;

export const registerAccountRingDisconnect = (disconnect: () => Promise<unknown>) => {
  disconnectCurrentRing = disconnect;
};

export const disconnectRingForAccountSwitch = async () => disconnectCurrentRing?.();
