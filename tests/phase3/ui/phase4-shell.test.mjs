import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {test} from 'node:test';
import assert from 'node:assert/strict';

const web=path=>readFileSync(new URL('../../../apps/web/'+path,import.meta.url),'utf8');

test('only ip_test redirects the root away from the original history entry point',()=>{
  const root=web('app/page.tsx');
  assert.match(root,/if\(process\.env\.DEPLOY_MODE==='ip_test'\)redirect\('\/phase4-preview'\)/);
  assert.match(root,/<HistoryPage \{\.\.\.props\}\/>/);
  assert.match(web('app/phase4-preview/page.tsx'),/if\(process\.env\.DEPLOY_MODE!=='ip_test'\)notFound\(\)/);
});

test('both shells place connected navigation inside the rail and use bottom navigation on mobile',()=>{
  for(const path of ['src/ui/product-chat.tsx','app/phase4-preview/preview.tsx']){
    const source=web(path);
    const rail=source.match(/<aside[^]*?<\/aside>/)?.[0];
    assert.match(rail,/nav-rail/);
    assert.match(rail,/<CoachNavigation tabs=/);
    assert.ok(rail.indexOf('گفت‌وگوی تازه')<rail.indexOf('پوشهٔ جدید'));
    assert.ok(rail.indexOf('پوشهٔ جدید')<rail.indexOf('گفت‌وگوهای شما'));
    assert.ok(rail.indexOf('گفت‌وگوهای شما')<rail.indexOf('<CoachNavigation tabs='));
    assert.ok(rail.indexOf('<CoachNavigation tabs=')<rail.indexOf('history-sidebar-bottom'));
    assert.match(rail,/<div className="rail-content">/);
    assert.doesNotMatch(rail,/<hr\b/);
    assert.match(rail,/<summary className="nav-section-title">پوشه‌ها<\/summary>/);
    assert.match(rail,/<strong>دستیار هوشمند مالی<\/strong>/);
    assert.match(rail,/گفت‌وگوی تازه/);
    assert.match(rail,/پوشهٔ جدید/);
    assert.match(source,/<CoachNavigation mobile/);
    assert.match(source,/<header className="history-heading workspace-heading">[^]*?<CoachContextStrip[^]*?<\/header>/);
    assert.doesNotMatch(source,/FinancialTabs/);
    assert.doesNotMatch(source,/className=.*coach-nav/);
  }
  const styles=web('app/history/history.css');
  assert.match(styles,/\.rail-content > \.history-sidebar-scroll\{max-height:[^}]+\}/);
  assert.match(styles,/\.nav-rail > \.history-sidebar-bottom\{[^}]*margin-top:auto;[^}]*border:0\}/);
  assert.doesNotMatch(styles,/\.financial-tabs|\.nav-rail > \.history-sidebar-scroll\{[^}]*border-top/);
  assert.match(styles,/@media\(max-width:820px\)\s*\{\s*\.mobile-nav\s*\{/);
});

test('financial panels expose a dashboard drawer, staged import and single-step quiz',()=>{
  const panels=web('src/ui/coach-panels.tsx');
  assert.match(panels,/coach-overlay coach-drawer/);
  assert.match(panels,/<DocumentPanel csrf=\{csrf\} onApplied=/);
  assert.match(panels,/questions_json\.slice\(step,step\+1\)/);
  assert.match(panels,/تحلیل در چت/);
  assert.match(panels,/className="dashboard-grid dashboard-overview"/);
  assert.match(panels,/className="assessment-overview"/);
  assert.match(panels,/className="actions-heading"[^]*?ساخت برنامهٔ پیشنهادی/);
  const navigation=panels.slice(panels.indexOf('export function CoachNavigation'),panels.indexOf('type ContextTask'));
  assert.doesNotMatch(navigation,/پرونده مالی من|FinancialTabs/);
  assert.match(navigation,/railTabs\.map[\s\S]*?onNavigate\(tab\)[\s\S]*?tab==='profile'&&<span className="coach-chip"/);
  assert.match(panels,/profile:'داشبورد مالی من'[^]*assessment:'آزمون‌ها و ارزیابی'[^]*actions:'برنامه اقدام و کاربرگ‌ها'/);
});

test('Persian prose isolates negative amounts and percentages as left-to-right tokens',()=>{
  const require=createRequire(new URL('../../../apps/web/package.json',import.meta.url));
  const ts=require('typescript');
  const {createElement}=require('react');
  const {renderToStaticMarkup}=require('react-dom/server');
  const {outputText}=ts.transpileModule(web('src/ui/answer-markdown.tsx'),{
    compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX},
  });
  const compiled={exports:{}};
  new Function('require','exports',outputText)(require,compiled.exports);
  const markup=renderToStaticMarkup(createElement(compiled.exports.BidiText,{
    text:'مازاد -2 میلیون تومان، تغییر −20%، نرخ ۱۵٪، مرجع A-12.',
  }));
  assert.match(markup,/<bdi dir="rtl"><bdi dir="ltr">−۲<\/bdi> میلیون تومان<\/bdi>/);
  assert.match(markup,/<bdi dir="ltr">−۲۰٪<\/bdi>/);
  assert.match(markup,/<bdi dir="ltr">۱۵٪<\/bdi>/);
  assert.match(markup,/<bdi>A-12<\/bdi>/);
});

test('both chat shells share the IME-safe composer and message controls',()=>{
  const require=createRequire(new URL('../../../apps/web/package.json',import.meta.url));
  const ts=require('typescript');
  const {outputText}=ts.transpileModule(web('src/ui/chat-controls.tsx'),{
    compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX},
  });
  const compiled={exports:{}};
  new Function('require','exports',outputText)(require,compiled.exports);
  for(const [changes,prevents,submits] of [
    [{},true,true],[{shiftKey:true},false,false],[{composing:true},false,false],
    [{keyCode:229},false,false],[{key:'a'},false,false],
    [{value:'  '},true,false],[{disabled:true},true,false],
  ]){
    const value={key:'Enter',keyCode:13,value:'سلام',...changes};
    let prevented=false,submitted=false;
    compiled.exports.sendOnEnter({...value,nativeEvent:{isComposing:value.composing},
      preventDefault(){prevented=true;},
      currentTarget:{value:value.value,disabled:value.disabled,form:{requestSubmit(){submitted=true;}}},
    });
    assert.equal(prevented,prevents);
    assert.equal(submitted,submits);
  }
  for(const file of ['app/phase4-preview/preview.tsx','src/ui/product-chat.tsx']){
    const source=web(file);
    assert.match(source,/onKeyDown=\{sendOnEnter\}/);
    assert.match(source,/<CopyMessage /);
    assert.match(source,/<FolderMenu /);
  }
});


test('preview role routes use an independent shell and production uses signed role access',()=>{
  const member=web('app/phase4-preview/preview.tsx');
  const preview=web('app/phase4-preview/[role]/page.tsx');
  const production=web('app/workspace/[role]/page.tsx');
  assert.doesNotMatch(member,/switchActor|نقش پیش‌نمایش|AdminPanel|HrPanel|SpecialistPanel/);
  assert.match(preview,/DEPLOY_MODE!==['"]ip_test['"]/);
  assert.match(preview,/<RoleWorkspace/);
  assert.match(production,/productRequest\('coach-access',active\)/);
  assert.match(production,/if\(!permitted\)notFound\(\)/);
  assert.doesNotMatch(web('src/ui/role-workspace.tsx'),/history-sidebar|nav-new-chat/);
});

test('shared money fields preserve exact values and format Persian and ASCII amounts',()=>{
  const require=createRequire(new URL('../../../apps/web/package.json',import.meta.url));
  const ts=require('typescript');
  const {outputText}=ts.transpileModule(web('src/ui/money-field.tsx'),{
    compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX},
  });
  const compiled={exports:{}};
  const resolveModule=name=>name==='./answer-markdown'?{}:require(name);
  new Function('require','exports',outputText)(resolveModule,compiled.exports);
  const {groupMoney,amountInToman,tomanLabel}=compiled.exports;
  assert.equal(groupMoney('10000000'),'10,000,000');
  assert.equal(groupMoney('۹۰۷۷۶۰۰۰'),'90,776,000');
  assert.equal(groupMoney('۱۲۳۴۵٫۶'),'12,345.6');
  assert.equal(amountInToman('90,776,000','toman'),90_776_000n);
  assert.equal(amountInToman('۱۰۰٬۰۰۰ ریال','toman'),10_000n);
  assert.equal(tomanLabel(90_776_000n),'۹۰ میلیون و ۷۷۶ هزار تومان');
  const panel=web('src/ui/coach-panels.tsx');
  const document=web('src/ui/document-panel.tsx');
  assert.match(panel,/onApplied=\{\(\)=>\{documents.current\?\.close\(\);setToast/);
  assert.match(panel,/onSave=\{\(\)=>\{editor.current\?\.close\(\);setToast/);
  assert.match(document,/if\(confirm\)onApplied\?\.\(\)/);
  assert.match(web('app/phase4-preview/preview.tsx'),/sendQuestion\(prompt,'assessment_analysis',undefined,true\)/);
});
