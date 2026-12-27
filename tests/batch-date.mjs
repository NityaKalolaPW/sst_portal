import assert from 'node:assert/strict';
import {batchDate} from '../src/batch-date.mjs';

assert.equal(batchDate(null), 'Not listed');
assert.equal(batchDate('2027-02-28T10:30:00Z'), '2027-02-28T10:30:00Z');
assert.equal(batchDate('2028-02-29'), '2028-02-29');
for (const invalid of ['2027-02-29', '2026-13-01', '2027-01-01T25:00:00Z', 'not a date', 123]) {
  assert.match(batchDate(invalid), /Invalid source date/);
}
assert.match(batchDate('1970-01-01T00:00:00Z'), /possible placeholder/);
assert.match(batchDate('2027-01-01T00:00:00'), /timezone not supplied/);
console.log('Batch source date handling passed.');
