// The money rules (SPEC.md section 6): pure computations on whole cents.

/** A hire of at least this many days gets the long-hire discount. */
const DISCOUNT_MIN_DAYS = 7;
const DISCOUNT_PERCENT = 10;

/** Each late day costs this many times a day's rate. */
const LATE_FEE_MULTIPLE = 2;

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

/** A tool reported lost costs this many days' rate. */
const LOSS_FEE_DAYS = 20;

/** The fee charged for a tool reported lost, for a rental at `rate` cents per day. */
export function lossFee(rate: number): number {
  return rate * LOSS_FEE_DAYS;
}

/**
 * The fee for returning a rental at `rate` `lateDays` days after its due day.
 * A punctual customer's first late day is free.
 */
export function lateFee(rate: number, lateDays: number, punctual: boolean): number {
  const chargedDays = punctual ? lateDays - 1 : lateDays;
  return LATE_FEE_MULTIPLE * rate * chargedDays;
}

/** Integer division of non-negative whole numbers, rounded down. */
function divideRoundingDown(dividend: number, divisor: number): number {
  return (dividend - (dividend % divisor)) / divisor;
}
