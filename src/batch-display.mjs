import {batchDate} from './batch-date.mjs';

export function sourceText(value) {
  if (typeof value !== 'string') return '';
  return value.replace(/<style\b[^>]*>[\s\S]*?<\/style\s*>/gi, ' ').replace(/<[^>]*>/g, ' ')
    .replace(/(?:^|\s)(?:[.#][\w-]+(?:\s+[.#][\w-]+)*)\s*\{[^{}]*\}/g, ' ').replace(/\s+/g, ' ').trim();
}

export function batchDescriptionSections(sourceGroups, fallback) {
  const groups = Array.isArray(sourceGroups) && sourceGroups.length
    ? sourceGroups.filter(Array.isArray)
    : fallback.map(value => typeof value === 'string' ? value.split(/\r?\n/) : []);
  const about = new Set();
  const notes = new Set();
  const numbered = /(?:^|\s)(?:[-•]\s*)?\d{1,2}\.\s+(?=\S)/;
  const labels = /(?=\b(?:Course Duration|Validity|Tracker 360|Schedule|Subjects)\s*:)/i;
  for (const group of groups) {
    let inNotes = false;
    for (const raw of group) {
      const text = sourceText(raw);
      if (!text) continue;
      const firstNumbered = text.search(numbered);
      if (!inNotes) {
        const overview = firstNumbered < 0 ? text : text.slice(0, firstNumbered);
        for (const row of overview.split(labels).map(value => value.trim()).filter(Boolean)) about.add(row);
      }
      if (inNotes || firstNumbered >= 0) {
        const remaining = (inNotes ? text : text.slice(firstNumbered)).trim();
        for (const note of remaining.split(/\s+(?=(?:[-•]\s*)?\d{1,2}\.\s+\S)/)) {
          const value = note.replace(/^(?:[-•]\s*)?\d{1,2}\.\s+/, '').trim();
          if (value) notes.add(value);
        }
        inNotes = true;
      }
    }
  }
  return {about: [...about], notes: [...notes]};
}

export function displayMoney(value, currency) {
  if (!['number','string'].includes(typeof value) || (typeof value === 'string' && !value.trim())) return 'Not listed';
  const number = Number(value);
  if (!Number.isFinite(number) || number < 0) return 'Not listed';
  const formatted = new Intl.NumberFormat('en-IN', {minimumFractionDigits:2, maximumFractionDigits:2}).format(number);
  const code = typeof currency === 'string' ? currency.trim() : '';
  if (!code) return `${formatted} (Currency unspecified)`;
  return code.toUpperCase() === 'INR' ? `₹${formatted}` : `${code} ${formatted}`;
}

export function testingFlag(value) {
  if (value === true) return 'Testing batch';
  if (value === false) return '';
  return 'Testing flag: unknown';
}

export function displayDate(value) {
  const checked = batchDate(value);
  if (checked !== value || typeof value !== 'string') return checked;
  if (!/[Tt].*(?:Z|[+-]\d\d:\d\d)$/.test(value)) return value;
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return 'Invalid source date — check source';
  return new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'}).format(date)+' IST';
}

export function planName(plan) {
  const name = typeof plan?.title === 'string' && plan.title.trim() ? plan.title : plan?.businessOffering;
  return typeof name === 'string' && name.trim() ? name.trim().replace(/_/g,' ') : 'Plan name not listed';
}

export function conflictingPrice(afterDiscount, total) {
  if (afterDiscount == null || total == null || String(afterDiscount).trim() === '' || String(total).trim() === '') return false;
  const alternate=Number(afterDiscount), advertised=Number(total);
  return Number.isFinite(alternate) && Number.isFinite(advertised) && alternate > 0 && advertised >= 0 && Math.abs(alternate-advertised) >= 0.005;
}

export function planFeatures(value) {
  if (value && !Array.isArray(value) && typeof value === 'object') return Object.entries(value)
    .filter(([label,flag]) => label.trim() && typeof flag === 'boolean')
    .map(([label,flag]) => ({label, included:flag}));
  if (Array.isArray(value)) return value.filter(item => item && typeof item === 'object').map(item => ({
    label:sourceText(item.item || item.label || item.displayName || ''),
    included:typeof item.enabled === 'boolean' ? item.enabled : null,
    description:sourceText(item.description || '')
  })).filter(item => item.label);
  return [];
}

export function textNotes(value) {
  if (typeof value === 'string') { const text=sourceText(value); return text ? [text] : []; }
  if (Array.isArray(value)) return value.flatMap(textNotes);
  if (!value || typeof value !== 'object') return [];
  return ['text','description','pointers','features','notes'].flatMap(key => textNotes(value[key]));
}

export function metadataParts(batch) {
  const values = [batch.exam, batch.primaryExam, batch.class && (/^class\s/i.test(String(batch.class)) ? batch.class : `Class ${batch.class}`), batch.language, batch.mode];
  const parts=values.flatMap(value => Array.isArray(value) ? value : [value])
    .filter(value => typeof value === 'string' && value.trim()).map(value => value.trim());
  return parts.filter((value,index) => parts.findIndex(x => x.toLowerCase() === value.toLowerCase()) === index);
}
