// The outside payment provider (FAKE.md). The tests supply it.

export type VerifyResult = { status: "ok" } | { status: "invalid" } | { status: "unavailable" };
export type ChargeResult =
  | { status: "ok" }
  | { status: "declined" }
  | { status: "unavailable" }
  /** The amount is above the account's limit for one charge; `value` is that limit in cents. */
  | { status: "limit"; value: number };
export type RefundResult = { status: "ok" } | { status: "unavailable" };

export interface Provider {
  verify(account: string): Promise<VerifyResult>;
  charge(account: string, cents: number): Promise<ChargeResult>;
  refund(account: string, cents: number): Promise<RefundResult>;
}
