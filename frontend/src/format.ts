const cache = new Map<string, Intl.NumberFormat>()

export function money(amount: string | number, currency: string): string {
  let f = cache.get(currency)
  if (!f) {
    f = new Intl.NumberFormat('en', { style: 'currency', currency, minimumFractionDigits: 2 })
    cache.set(currency, f)
  }
  return f.format(Number(amount))
}

export function day(iso: string): string {
  return new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString('en', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  })
}

export function month(iso: string): string {
  return new Date(`${iso.slice(0, 10)}T00:00:00`).toLocaleDateString('en', { year: 'numeric', month: 'long' })
}
