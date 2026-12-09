import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';

const require = createRequire(new URL('../../../apps/web/package.json', import.meta.url));
const {transpileModule, ModuleKind, JsxEmit} = require('typescript');
const {createElement} = require('react');
const {renderToStaticMarkup} = require('react-dom/server');
const source = readFileSync(new URL('../../../apps/web/src/ui/answer-markdown.tsx', import.meta.url), 'utf8');
const exports = {};
const {outputText} = transpileModule(source, {compilerOptions: {module: ModuleKind.CommonJS, jsx: JsxEmit.ReactJSX}});
new Function('require', 'exports', outputText)(require, exports);

test('answer Markdown renders typed notes, formulas, steps and flow as safe RTL markup', () => {
  const html = renderToStaticMarkup(createElement(exports.AnswerMarkdown, {text: [
    '> **نکتهٔ کلیدی:** متن',
    '',
    '> **هشدار ریسک:** <script>نامعتبر</script>',
    '',
    '> **تلنگر:** قبل از تصمیم مکث کنید.',
    '',
    '> هشدار: پیام پیشین',
    '',
    '> مثال واقعی: متن',
    '',
    '```formula', 'ارزش خالص = دارایی − بدهی', '```',
    '',
    'درآمد خالص = حقوق − کسورات',
    '',
    '1. دارایی', '2. بدهی',
    '',
    'درآمد ← کسورات ← خالص',
  ].join('\n')}));
  assert.match(html, /dir="rtl"/);
  for (const tone of ['tip', 'nudge', 'warning', 'example']) assert.match(html, new RegExp(`answer-markdown-note--${tone}`));
  assert.equal((html.match(/class="answer-markdown-formula" dir="rtl"/g) ?? []).length, 2);
  assert.match(html, /ارزش خالص = دارایی − بدهی/);
  assert.match(html, /<ol[^>]+answer-markdown-stepper/);
  assert.match(html, /answer-markdown-step-number[^>]*>۲/);
  assert.equal((html.match(/class="answer-markdown-flow-chip"/g) ?? []).length, 3);
  assert.match(html, /note--nudge"><span class="answer-markdown-nudge-icon" aria-hidden="true">✧<\/span><span><strong>تلنگر:<\/strong>/u);
  assert.match(html, /note--warning"><span class="answer-markdown-alert" aria-hidden="true">⚠<\/span><span>هشدار: پیام پیشین/u);
  assert.doesNotMatch(html, /<script>/);
});
