export function filterRecords(records, {query = '', group = '', filledBy = ''} = {}) {
  const tokens = query.normalize('NFKC').toLocaleLowerCase('en').trim().split(/\s+/).filter(Boolean);
  return records.filter(r => {
    if (r.status !== 'source_consistent' || (group && r.group !== group)) return false;
    if (filledBy && (r.kind !== 'form' || r.filledBy !== filledBy)) return false;
    const text = [r.name, r.group, r.purpose, r.filledBy, r.tracker?.title,
      ...(r.contacts || []).flatMap(c => [c.role, c.value?.text]), ...(r.notes || [])]
      .filter(Boolean).join(' ').normalize('NFKC').toLocaleLowerCase('en');
    return tokens.every(token => text.includes(token));
  });
}
