// The money rules (SPEC.md section 6): pure computations on whole cents.

/** A hire of at least this many days gets the long-hire discount. */
const DISCOUNT_MIN_DAYS = 7;
const DISCOUNT_PERCENT = 10;

/** Each late day costs this fraction of a day's rate. */
const LATE_FEE_NUMERATOR = 3;
const LATE_FEE_DENOMINATOR = 2;

/** The price of hiring for `days` days at `rate` cents per day, after any long-hire discount. */
export function rentalPrice(rate: number, days: number): number {
  const fullPrice = rate * days;
  if (days < DISCOUNT_MIN_DAYS) {
    return fullPrice;
  }
  return fullPrice - divideRoundingDown(fullPrice * DISCOUNT_PERCENT, 100);
}

/** A regular customer pays 5 % less than the ordinary price, rounded down. */
const REGULAR_DISCOUNT_DIVISOR = 20;

/** The price of hiring for `days` days at `rate`: the ordinary price, or the regular price for a regular customer. */
export function hirePrice(rate: number, days: number, regular: boolean): number {
  const price = rentalPrice(rate, days);
  return regular ? price - divideRoundingDown(price, REGULAR_DISCOUNT_DIVISOR) : price;
}

/**
 * The price of hiring `extraDays` more days, for a rental at `rate` that has
 * been hired for `daysHired` days so far: the difference between the prices
 * of the longer and the current hire, both ordinary or both regular.
 */
export function extensionPrice(
  rate: number,
  daysHired: number,
  extraDays: number,
  regular: boolean,
): number {
  return hirePrice(rate, daysHired + extraDays, regular) - hirePrice(rate, daysHired, regular);
}

/** The fee for returning a rental at `rate` `lateDays` days after its due day. */
export function lateFee(rate: number, lateDays: number): number {
  return divideRoundingDown(lateDays * rate * LATE_FEE_NUMERATOR, LATE_FEE_DENOMINATOR);
}

/** Integer division of non-negative whole numbers, rounded down. */
function divideRoundingDown(dividend: number, divisor: number): number {
  return (dividend - (dividend % divisor)) / divisor;
}
