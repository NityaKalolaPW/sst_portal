"""Compile Python in memory, parse browser JS, exercise actual search module."""
import base64
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
for folder in ('src','deployment','docs','scripts','tests','.github/workflows'):
    for path in (ROOT/folder).rglob('*'):
        if path.is_file() and path.suffix in {'.py','.js','.mjs','.cjs','.html','.md','.css','.json','.sql','.in','.yml','.yaml','.txt'}:
            path.read_text(encoding='utf-8')
print('UTF-8 source and documentation: passed')
for path in [ROOT / 'server.py', *ROOT.glob('src/*.py'), *ROOT.glob('scripts/*.py'), *ROOT.glob('tests/*.py'), *ROOT.glob('deployment/*.py')]:
    compile(path.read_text(encoding='utf-8'), str(path), 'exec')
print('Python compilation: passed')


class Markup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []

    def handle_starttag(self, tag, attributes):
        self.ids.extend(value for name, value in attributes if name == 'id')


markup = Markup()
markup.feed((ROOT / 'src/index.html').read_text(encoding='utf-8'))
assert len(markup.ids) == len(set(markup.ids)), 'Duplicate HTML IDs'
selectors = set()
for path in ROOT.glob('src/*.js'):
    selectors.update(re.findall(r'''\$\(['"]#([A-Za-z0-9_-]+)['"]\)''', path.read_text(encoding='utf-8')))
assert not selectors - set(markup.ids), f'Missing HTML elements: {selectors - set(markup.ids)}'
app_source = (ROOT / 'src/app.js').read_text(encoding='utf-8')
assert 'if (sessionUser) await loadDirectory();' in app_source, 'Directory startup must wait for an authenticated session'
assert not any(marker in app_source for marker in ('\ufffd','Â·','â†—','} ? Ends','record ?',"} ? \u0024{","join(' ? ')")), 'Broken batch separators'
print('HTML IDs and JavaScript selector wiring: passed')
node = shutil.which('node')
if not node:
    raise SystemExit('Node is needed only for JavaScript verification; app runtime uses Python.')
for path in [*ROOT.glob('src/*.js'), *ROOT.glob('src/*.mjs')]:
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
subprocess.run([node,'--input-type=commonjs'],input=(ROOT/'tests/gateway.cjs').read_bytes(),check=True,cwd=ROOT)
subprocess.run([node, str(ROOT/'tests/google-button.cjs')], check=True, cwd=ROOT)
subprocess.run([node, str(ROOT/'tests/batch-date.mjs')], check=True, cwd=ROOT)
subprocess.run([node, str(ROOT/'tests/batch-display.mjs')], check=True, cwd=ROOT)
subprocess.run([node, str(ROOT/'tests/batch-search.cjs')], check=True, cwd=ROOT)
subprocess.run([node, str(ROOT/'tests/auth-retry.cjs')], check=True, cwd=ROOT)
