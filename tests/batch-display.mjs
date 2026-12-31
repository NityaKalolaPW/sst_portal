import assert from 'node:assert/strict';
import {batchDescriptionSections, displayMoney, displayDate, sourceText, planName, planFeatures, textNotes, metadataParts, conflictingPrice, testingFlag} from '../src/batch-display.mjs';

assert.deepEqual(batchDescriptionSections([['Course Duration: Nov to Feb', 'Exam guidance', '01. Live practice', '02. Study kit']], []),
  {about:['Course Duration: Nov to Feb','Exam guidance'],notes:['Live practice','Study kit']});
assert.deepEqual(batchDescriptionSections(undefined, ['Course Duration: Nov to Feb Validity: June Subjects: Physics 01. Live practice']),
  {about:['Course Duration: Nov to Feb','Validity: June','Subjects: Physics'],notes:['Live practice']});

assert.equal(displayMoney(999.1999999999998, 'INR'), '₹999.20');
for (const currency of [null,'',' ',undefined]) assert.equal(displayMoney(999.1999999999998, currency), '999.20 (Currency unspecified)');
assert.equal(testingFlag(true),'Testing batch');
assert.equal(testingFlag(false),'');
for (const flag of [null,'',undefined,'false']) assert.equal(testingFlag(flag),'Testing flag: unknown');
assert.equal(displayMoney(12.5, 'USD'), 'USD 12.50');
assert.equal(conflictingPrice(0,1499),false);
assert.equal(conflictingPrice('0',1499),false);
assert.equal(conflictingPrice(1400,1499),true);
assert.equal(conflictingPrice(null,1499),false);
assert.equal(conflictingPrice(1400,null),false);
assert.equal(conflictingPrice(999.2,999.1999999999998),false);
for (const invalid of [null, '', [], {}, false, 'bad', -1]) assert.equal(displayMoney(invalid, 'INR'), 'Not listed');
assert.match(displayDate('2026-06-04T00:00:00.000Z'), /4 Jun 2026.*IST/);
assert.match(displayDate('2026-02-30'), /Invalid source date/);
assert.match(displayDate('2026-06-04T00:00:00'), /timezone not supplied/);
assert.equal(sourceText('.desc-container { display: flex; } .desc-row { padding: 4px; } 01. Source note'), '01. Source note');
assert.equal(sourceText('<style>.x {color:red}</style><p>Notes</p>'), 'Notes');
assert.equal(planName({title:'',businessOffering:'INFINITY_PRO'}), 'INFINITY PRO');
assert.deepEqual(planFeatures({'Classroom Notes':true, 'Exam kit':false, 'Unknown':null}), [
  {label:'Classroom Notes',included:true}, {label:'Exam kit',included:false}
]);
assert.deepEqual(planFeatures([{item:'Lecture',enabled:true,description:'Live'}]),[{label:'Lecture',included:true,description:'Live'}]);
assert.deepEqual(textNotes({pointers:[{text:'Live classes',image:'https://example.test/icon.svg'}]}), ['Live classes']);
assert.deepEqual(metadataParts({exam:['IIT-JEE'],primaryExam:'IIT-JEE',class:'11',language:'Marathi',mode:'ONLINE'}),
  ['IIT-JEE','Class 11','Marathi','ONLINE']);
console.log('Readable batch display assertions passed.');
