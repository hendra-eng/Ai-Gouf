/* Run from project root: node tests/ui/check_zafeb_dropdowns.cjs */
const fs = require('fs');
const path = require('path');
const ts = require('typescript');
const React = require('react');
const render = require('react-dom/server').renderToStaticMarkup;
const Module = require('module');
const assert = require('assert/strict');
let migrated = 0, raw = [];
function walk(dir) {
  for (const f of fs.readdirSync(dir, { withFileTypes: true })) {
    const file = path.join(dir, f.name);
    if (f.isDirectory()) { walk(file); continue; }
    if (!/\.(tsx|jsx)$/.test(file)) continue;
    const sf = ts.createSourceFile(file, fs.readFileSync(file, 'utf8'), ts.ScriptTarget.Latest, true);
    const visit = node => {
      if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
        const tag = node.tagName.getText(sf);
        if (tag === 'ZafebSelect') migrated++;
        if (tag === 'select' && !file.endsWith('ZafebSelect.tsx')) raw.push(file);
      }
      ts.forEachChild(node, visit);
    };
    visit(sf);
  }
}
walk('src');
assert(migrated >= 245, 'Converted select definitions are missing');
assert.deepEqual(raw, [], 'Unconverted native select locations');
const file = path.resolve('src/components/shared/ZafebSelect.tsx');
const js = ts.transpileModule(fs.readFileSync(file, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true }
}).outputText;
const mod = new Module(file, module);
mod.filename = file;
mod.paths = module.paths;
mod._compile(js, file);
const ZafebSelect = mod.exports.default;
const html = render(React.createElement(ZafebSelect, {
  name: 'status', required: true, value: 'posted', disabled: false, onChange: () => {}
}, React.createElement('option', { value: 'draft' }, 'Draft'),
React.createElement('option', { value: 'posted' }, 'Posted')));
assert.match(html, /name="status"/);
assert.match(html, /required=""/);
assert.match(html, /value="posted" selected=""/);
assert.match(html, /data-zafeb-select=""/);
const disabled = render(React.createElement(ZafebSelect, { value: '', disabled: true, onChange: () => {} }, React.createElement('option', { value: '' }, 'All')));
assert.match(disabled, /disabled=""/);
const multi = render(React.createElement(ZafebSelect, { multiple: true, value: ['a'], onChange: () => {} }, React.createElement('option', { value: 'a' }, 'A')));
assert.doesNotMatch(multi, /data-zafeb-select/);
console.log('PASS:', migrated, 'select definitions; native form value, required, disabled and multiple semantics.');
