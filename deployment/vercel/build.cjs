const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '../..');
const output = path.join(root, 'dist');
fs.mkdirSync(output, {recursive: true});
const assets = ['index.html', 'style.css', 'app.js', 'announcements.js', 'users.js', 'search.mjs', 'batch-date.mjs', 'batch-display.mjs', 'sst-connect-logo.png'];
for (const entry of fs.readdirSync(output)) {
  if (!assets.includes(entry)) throw new Error('Unexpected file in dist; inspect artifacts before building');
}
for (const file of assets) {
  const source = path.join(root,'src',file), target = path.join(output,file);
  fs.copyFileSync(source,target);
}
console.log('Prepared frontend assets only. No local records or credentials copied.');
