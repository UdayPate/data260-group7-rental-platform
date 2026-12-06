// A random UUID (version 4) for trace ids and idempotency keys.
//
// crypto.randomUUID() only exists on "secure" pages (https, or http://localhost). The AWS server is
// plain http://<ip>, where it is missing, so there we build the same kind of UUID from
// crypto.getRandomValues(), which works on every page.
export function newUuid(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID()

  const bytes = crypto.getRandomValues(new Uint8Array(16)) // 128 random bits
  bytes[6] = (bytes[6] & 0x0f) | 0x40 // version 4: the 13th hex digit is "4"
  bytes[8] = (bytes[8] & 0x3f) | 0x80 // variant 1: the 17th hex digit is 8, 9, a or b
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}
