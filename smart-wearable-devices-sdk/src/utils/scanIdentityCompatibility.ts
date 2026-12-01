// Runtime-only evidence from an explicitly selected, fresh legacy scan.
// Never restore this mapping from storage or infer it from matching suffixes.
const pairs = new Map<string, string>();
const key = (v: unknown) => String(v || '').replace(/[:-]/g, '').toUpperCase();
export const rememberScanIdentityPair = (id: string, mac: string) => {
  if (key(id).length === 12 && key(mac).length === 12) pairs.set(key(id), key(mac));
};
export const matchesScanIdentityPair = (id: unknown, mac: unknown, rawMac: unknown) =>
  Boolean(key(id) && key(rawMac) === key(id) && pairs.get(key(id)) === key(mac));

// Reconstruct only the observed compact 10FF layout from a NEW scan. This is
// compatibility evidence for two parsers, not a persisted or inferred MAC alias.
export const restoreCompactScanIdentityPair = (id: unknown, boundMac: unknown, explicitMac: unknown,
  rawMac: unknown, advertisHex: unknown, lastSeenAt: number, now: number, ttl: number) => {
  const hex = typeof advertisHex === 'string' ? advertisHex.toUpperCase() : '';
  const age = now - lastSeenAt;
  if (!/^10FF[0-9A-F]{14}$/.test(hex) || !lastSeenAt || age < 0 || age > ttl) return false;
  const reverse = (s: string) => s.match(/../g)!.reverse().join('');
  const platform = reverse(hex.slice(4, 16));
  const stable = reverse(hex.slice(6, 18));
  if (platform === stable || key(id) !== platform || key(rawMac) !== platform ||
      key(boundMac) !== stable || key(explicitMac) !== stable) return false;
  rememberScanIdentityPair(String(id), String(boundMac));
  return true;
};
