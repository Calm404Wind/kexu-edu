// Match the family intake phone key without changing how the contact is displayed.
const textKey = value => String(value ?? '').normalize('NFKC').trim().toLowerCase();
export const phoneKey = value => textKey(value).replace(/\D/g, '');

export function contactSearch(query) {
  const text = textKey(query);
  // A student ID or receipt containing digits must not match an unrelated telephone.
  const digits = /^[+()\s.\d-]+$/.test(text) ? phoneKey(text) : '';
  return (phone, fields) => !text || (digits && phoneKey(phone).includes(digits)) ||
    fields.some(value => textKey(value).includes(text));
}
