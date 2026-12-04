/** Share counts and exchange rates as recorded, without trailing zeros: "10", "0.5", "1.5234". */
export function formatQuantity(value: string, locale: string): string {
  return new Intl.NumberFormat(locale, { maximumFractionDigits: 8 }).format(Number(value));
}

/** Money with an explicit sign for gains and cash movements: "+A$12.00", "−A$3.50". */
export function formatSignedMoney(value: string, currency: string, locale: string): string {
  const amount = Number(value);
  const text = new Intl.NumberFormat(locale, {
    style: 'currency',
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(Math.abs(amount));
  if (amount === 0) return text;
  return `${amount > 0 ? '+' : '−'}${text}`;
}
