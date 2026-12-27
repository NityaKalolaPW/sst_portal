// Preserve source values: a display warning is not an eligibility decision.
export function batchDate(value) {
  if (value == null || value === '') return 'Not listed';
  if (typeof value !== 'string') return 'Invalid source date — check source';
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-]\d{2}:\d{2})?)?$/.exec(value);
  if (!match) return 'Invalid source date — check source';
  const [, year, month, day, hour, minute, second, zone] = match;
  const date = new Date(`${year}-${month}-${day}T00:00:00Z`);
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== `${year}-${month}-${day}` ||
      (hour !== undefined && (+hour > 23 || +minute > 59 || +second > 59)) ||
      (zone && zone !== 'Z' && (+zone.slice(1, 3) > 23 || +zone.slice(4) > 59))) {
    return 'Invalid source date — check source';
  }
  const warning = ['1900', '1970', '9999'].includes(year) ? 'possible placeholder; check source'
    : hour !== undefined && !zone ? 'timezone not supplied' : '';
  return warning ? `${value} (${warning})` : value;
}
