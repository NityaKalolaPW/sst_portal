"""Compile Python in memory, parse browser JS, exercise actual search module."""
import base64
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
for path in [ROOT / 'server.py', *ROOT.glob('src/*.py'), *ROOT.glob('scripts/*.py'), *ROOT.glob('tests/*.py')]:
    compile(path.read_text(encoding='utf-8'), str(path), 'exec')
print('Python compilation: passed')
node = shutil.which('node')
if not node:
    raise SystemExit('Node is needed only for JavaScript verification; app runtime uses Python.')
for path in [ROOT / 'src/app.js', ROOT / 'src/search.mjs']:
    subprocess.run([node, '--input-type=module', '--check'], input=path.read_bytes(), check=True)
module = base64.b64encode((ROOT / 'src/search.mjs').read_bytes()).decode()
script = """
import assert from 'node:assert/strict';
const {filterRecords} = await import('data:text/javascript;base64,MODULE');
const records = [
 {kind:'form', name:'Test refund', group:'Batch', filledBy:'Student',purpose:'duplicate payment',status:'source_consistent'},
 {kind:'form', name:'Test shift', group:'ECOM', filledBy:'Agent',purpose:'language change',status:'source_consistent'},
 {kind:'escalation',name:'Test exam',group:'Category',status:'source_consistent',contacts:[{role:'L1',value:{text:'Synthetic Person'}}]},
 {kind:'form',name:'Unresolved refund',group:'Batch',filledBy:'Student',status:'blocked'}];
assert.equal(filterRecords(records).length,3);
assert.deepEqual(filterRecords(records,{query:'  REFUND payment  '}).map(r=>r.name),['Test refund']);
assert.equal(filterRecords(records,{query:'shift',group:'Batch'}).length,0);
assert.equal(filterRecords(records,{filledBy:'Agent'}).length,1);
assert.equal(filterRecords(records,{query:'Synthetic Person'}).length,1);
assert.equal(filterRecords(records,{query:'not-found'}).length,0);
assert.equal(filterRecords(records,{group:'Category',filledBy:'Student'}).length,0);
console.log('Browser JavaScript syntax and search assertions: passed');
""".replace('MODULE', module)
subprocess.run([node, '--input-type=module'], input=script.encode('utf-8'), check=True)
