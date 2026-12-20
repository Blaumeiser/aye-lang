// The money rules (SPEC.md section 6): pure computations on whole cents.

/** A hire of at least this many days gets the long-hire discount. */
const DISCOUNT_MIN_DAYS = 7;
const DISCOUNT_PERCENT = 10;

/** Each late day costs this many days' rate. */
const LATE_FEE_DAYS_PER_LATE_DAY = 2;

/** The price of hiring for `days` days at `rate` cents per day, after any long-hire discount. */
export function rentalPrice(rate: number, days: number): number {
  const fullPrice = rate * days;
  if (days < DISCOUNT_MIN_DAYS) {
    return fullPrice;
  }
  return fullPrice - divideRoundingDown(fullPrice * DISCOUNT_PERCENT, 100);
}

/**
 * The price of hiring `extraDays` more days, for a rental at `rate` that has
 * been hired for `daysHired` days so far: the difference between the prices
 * of the longer and the current hire.
 */
export function extensionPrice(rate: number, daysHired: number, extraDays: number): number {
  return rentalPrice(rate, daysHired + extraDays) - rentalPrice(rate, daysHired);
}

/**
 * The fee for a rental at `rate` that is `lateDays` days late. A punctual
 * customer's first late day is free.
 */
export function lateFee(rate: number, lateDays: number, punctual: boolean): number {
  const chargedDays = punctual ? lateDays - 1 : lateDays;
  return LATE_FEE_DAYS_PER_LATE_DAY * rate * chargedDays;
}

/** A tool reported lost costs its customer this many days of hire at the rental's rate. */
const LOSS_FEE_DAYS = 20;

/** The fee for a tool reported lost on a rental at `rate` cents per day. */
export function lossFee(rate: number): number {
  return rate * LOSS_FEE_DAYS;
}

/** Integer division of non-negative whole numbers, rounded down. */
function divideRoundingDown(dividend: number, divisor: number): number {
  return (dividend - (dividend % divisor)) / divisor;
}
