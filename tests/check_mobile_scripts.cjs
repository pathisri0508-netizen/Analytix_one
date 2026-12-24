const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync('Analytix_one_mobile.html', 'utf8');
const start = '<script type="__bundler/template">';
const offset = html.indexOf(start) + start.length;
const template = JSON.parse(html.slice(offset, html.indexOf('</script>', offset)));
let count = 0;
for (const script of template.matchAll(/<script([^>]*)>([\s\S]*?)<\/script>/g)) {
  if (!script[2].trim()) continue;
  new vm.Script(script[2]);
  count++;
}
console.log('Parsed inline scripts:', count);
