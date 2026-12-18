import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {panelSlots,panelStyles,panelSections,panelTitle,panelEnabled,availablePanels,navigationPanels,workspacePanels,isPagePanel} from '../../../apps/web/src/ui/panel-slots.ts';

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
    assert.match(rail,/<strong className="rail-label">دستیار هوشمند مالی<\/strong>/);
    assert.match(rail,/گفت‌وگوی تازه/);
    assert.match(rail,/پوشهٔ جدید/);
    assert.match(source,/<CoachNavigation mobile/);
    assert.match(source,/<header className="history-heading workspace-heading">[^]*?<CoachContextStrip[^]*?<\/header>/);
    assert.doesNotMatch(source,/FinancialTabs/);
    assert.doesNotMatch(source,/className=.*coach-nav/);
  }
  const styles=web('app/history/history.css');
  assert.match(styles,/\.rail-content > \.history-sidebar-scroll\{[^}]*min-height:0;flex:0 1 auto\}/);
  assert.match(styles,/\.nav-rail > \.history-sidebar-bottom\{[^}]*margin-top:auto;[^}]*border:0\}/);
  assert.doesNotMatch(styles,/\.financial-tabs|\.nav-rail > \.history-sidebar-scroll\{[^}]*border-top/);
  assert.match(styles,/@media\(max-width:820px\)\s*\{\s*\.mobile-nav\s*\{/);
});

test('financial panels expose a unified dashboard modal, staged import and single-step quiz',()=>{
  const panels=web('src/ui/coach-panels.tsx');
  assert.match(web('src/ui/memar-panels.tsx'),/<UnifiedModal ref=\{dialog\} title=\{editing\?/);
  assert.match(panels,/<DocumentPanel csrf=\{csrf\} onApplied=/);
  assert.match(panels,/questions_json\.slice\(step,step\+1\)/);
  assert.doesNotMatch(panels,/تحلیل در چت/);
  assert.match(panels,/خلاصهٔ تحلیل وضعیت مالی/);
  assert.match(panels,/className="dashboard-overview\b/);
  assert.match(panels,/<Card className="assessment-overview\b/);
  assert.match(panels,/className="actions-heading\b[^]*?ساخت برنامهٔ پیشنهادی/);
  const navigation=panels.slice(panels.indexOf('export function CoachNavigation'),panels.indexOf('type ContextTask'));
  assert.doesNotMatch(navigation,/پرونده مالی من|FinancialTabs/);
  assert.match(navigation,/railTabs\.map[\s\S]*?onNavigate\(tab\)[\s\S]*?tab==='profile'&&<Badge[^>]*className="rail-label/);
  assert.equal(panelSlots.profile.title,'داشبورد مالی من');
  assert.equal(panelSlots.assessment.title,'آزمون‌ها و ارزیابی');
  assert.equal(panelSlots.actions.title,'برنامه اقدام و کاربرگ‌ها');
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
  assert.match(panel,/onSave=\{\(\)=>\{setToast/);
  assert.match(document,/if\(confirm\)onApplied\?\.\(\)/);
  assert.match(web('app/phase4-preview/preview.tsx'),/connected:turn.connected/);
});

test('financial form errors map statuses and never display raw backend text',()=>{
  const require=createRequire(new URL('../../../apps/web/package.json',import.meta.url));
  const ts=require('typescript');
  const {outputText}=ts.transpileModule(web('src/ui/persian-errors.ts'),{
    compilerOptions:{module:ts.ModuleKind.CommonJS},
  });
  const compiled={exports:{}};
  new Function('require','exports',outputText)(require,compiled.exports);
  const {persianError,FormError}=compiled.exports;
  assert.equal(persianError(new FormError(422)),'مقادیر این فرم را بررسی و دوباره ذخیره کنید.');
  assert.doesNotMatch(persianError(new Error('invalid currency amount')),/[A-Za-z]/);
  assert.match(persianError({status:409,detail:'conflict'}),/نسخهٔ ذخیره‌شده/);
});

test('wizard report uses domain scores and custom progress, and money controls have no range sliders',()=>{
  const panels=web('src/ui/coach-panels.tsx');
  const wizard=panels.slice(panels.indexOf('function PackAttempt'),panels.indexOf('type ActionTask'));
  assert.doesNotMatch(wizard,/<(?:fieldset|legend|progress)\b|ذخیره شد|پاسخ‌های بررسی‌شده/);
  assert.match(wizard,/خروج بدون ذخیره/);
  assert.match(panels,/axes:wheel\.domains\.map/);
  assert.match(panels,/امتیاز شش محور/);
  assert.match(panels,/status\?\?'تکمیل‌نشده'/);
  for(const path of ['money-field','coach-panels','document-panel','memar-panels']){
    assert.doesNotMatch(web('src/ui/'+path+'.tsx'),/type="range"/);
  }
  assert.match(web('src/ui/memar-panels.tsx'),/className="coach-result purchase-result"/);
});

test('financial panels scope their edits, priorities and assessment catalog',()=>{
  const panels=web('src/ui/coach-panels.tsx');
  assert.match(panels,/جبران کسری جریان نقد[\s\S]*تکمیل صندوق اضطراری[\s\S]*weakestAxis/);
  assert.match(panels,/items\.filter\(isCatalogPack\)/);
  assert.match(panels,/<SatisfactionScore/);
  assert.match(panels,/aria-label="پیشرفت و اثر برنامه"/);
  const css=web('app/history/history.css');
  assert.doesNotMatch(css,/\.assessment-summary\{[^}]*overflow/);
  const profile=web('src/ui/memar-panels.tsx');
  for(const name of ['cash','funds','balance'])assert.match(profile,new RegExp("editing==='"+name+"'"));
});

test('learning uses the full-width shell, dedicated sidebar progress and shared modals',()=>{
  const shell=web('app/history/history.css');
  assert.match(shell,/\.coach-scroll\{width:100%;flex:1;min-height:0;overflow-y:auto/);
  assert.match(shell,/\.coach-panel\{height:auto;overflow:visible/);
  const panels=web('src/ui/coach-panels.tsx');
  assert.equal(panelSlots.learning.flag,'learning');
  assert.ok(navigationPanels(availablePanels({authenticated:true},{learning:true,worksheets:true}),false,{learning:true,worksheets:true}).includes('learning'));
  assert.match(panels,/aria-label="تعداد دوره‌ها"/);
  const learning=web('src/ui/learning-panel.tsx');
  assert.match(learning,/api\('learning\/activity','POST'/);
  assert.match(learning,/api\('learning\/certificate','POST'/);
  assert.match(learning,/<UnifiedModal ref=\{dialog\}/);
  assert.match(learning,/window\.print\(\)/);
  assert.match(learning,/requestFullscreen\(\)/);
  assert.match(learning,/className="academy-quiz-page"/);
  assert.doesNotMatch(learning,/<progress|<fieldset|<legend/);
});

test('academy uses the shared kit and reserves fullscreen for video',()=>{
  const learning=web('src/ui/learning-panel.tsx');
  assert.doesNotMatch(learning,/academy-course-corner|دوره‌های شما/);
  assert.doesNotMatch(learning,/function CourseChat|academy-compose/);
  const cleo=web('src/ui/cleo.tsx');
  assert.match(cleo,/function CoachWidgets/);
  assert.match(cleo,/request\('plan\/tasks\/'\+task.id,'PATCH'/);
  assert.match(learning,/<Accordion[\s\S]*?<AccordionTrigger>/);
  assert.match(learning,/بازگشت به چت مربی هوشمند/);
  assert.match(learning,/allowFullScreen/);
  for(const path of ['src/ui/product-chat.tsx','app/phase4-preview/preview.tsx']){
    const shell=web(path);
    assert.match(shell,/sidebarCollapsed\?'menu':'collapse'/);
    const heading=shell.slice(shell.indexOf('workspace-heading'),shell.indexOf('</header>',shell.indexOf('workspace-heading')));
    assert.doesNotMatch(heading,/fullscreen|focus-toggle/);
  }
  const styles=web('app/globals.css');
  assert.match(styles,/@theme inline/);
  for(const color of ['#f5f7fb','#ffffff','#e2e8f0','#0f172a','#64748b','#1d4ed8','#059669','#d97706']){
    assert.ok(styles.includes(color),color);
  }
});

test('panel registry keeps authorized destinations and a bounded mobile primary row',()=>{
  const flags={learning:true,worksheets:true};
  const member=availablePanels({authenticated:true},flags);
  assert.deepEqual(member,['chat','profile','ledger','assessment','actions','learning','qa-bank','billing','support']);
  assert.deepEqual(navigationPanels(member,true,flags),['chat','profile','assessment','actions']);
  const drawer=navigationPanels(member,false,flags);
  for(const key of ['ledger','qa-bank','assessment','billing','support','learning'])assert.ok(drawer.includes(key));
  const admin=availablePanels({authenticated:true,admin:true,hr:true},flags);
  assert.ok(admin.includes('enrichment')&&admin.includes('admin'));
  assert.ok(!admin.includes('hr')&&!admin.includes('specialist'));
  const specialist=availablePanels({authenticated:true,specialist:true},flags);
  assert.ok(specialist.includes('enrichment')&&specialist.includes('specialist')&&!specialist.includes('admin'));
  assert.ok(availablePanels({authenticated:true,hr:true},flags).includes('hr'));
  assert.ok(!availablePanels({authenticated:false,admin:true,specialist:true,hr:true},flags).includes('enrichment'));
  assert.equal(isPagePanel('ledger'),true);
  assert.equal(isPagePanel('billing'),false);
  assert.equal(isPagePanel('support'),false);
  assert.ok(panelSections.includes('ledger')&&!panelSections.includes('billing'));
  for(const key of member)assert.ok(panelSlots[key].icon&&panelTitle(key,flags));
  for(const path of ['src/ui/product-chat.tsx','app/phase4-preview/preview.tsx']){
    const source=web(path);
    assert.match(source,/<CoachNavigation mobile[^]*?onOpenMore=/);
    assert.match(source,/availablePanels\(/);
    assert.match(source,/panelSlots\[.*\]\.surface==='account'/);
  }
  assert.match(web('src/ui/coach-panels.tsx'),/initiallyExpanded/);
});

test('optional flags hide learning and worksheet UI while preserving actions',()=>{
  const flags={learning:false,worksheets:false};
  const member=availablePanels({authenticated:true},flags);
  assert.ok(!member.includes('learning'));
  assert.ok(member.includes('actions'));
  assert.equal(panelEnabled('learning',flags),false);
  assert.equal(panelTitle('actions',flags),'برنامه اقدام');
  assert.ok(!navigationPanels(['chat','learning','actions'],false,flags).includes('learning'));
  const panels=web('src/ui/coach-panels.tsx');
  assert.match(panels,/panelFlags\.worksheets&&<WorksheetPanel/);
  assert.match(panels,/panelFlags\.learning&&<TabsContent value="courses"/);
  assert.match(panels,/if\(!panelEnabled\(section\)\)return null/);
  const cleo=web('src/ui/cleo.tsx');
  assert.match(cleo,/QUICK_COACH_TOOLS\.filter\(item=>item\.tool!=='lesson'\|\|panelFlags\.learning\)/);
  assert.match(cleo,/panelFlags\.learning&&<Button asChild[^]*?باز کردن درس کامل/);
  for(const path of ['src/ui/product-chat.tsx','app/phase4-preview/preview.tsx'])
    assert.match(web(path),/if\(!panelEnabled\('learning'\)\)/);
});

test('role workspace shares registry order and restricts billing/support management to admins',()=>{
  const keys=(role,access)=>workspacePanels(role,{authenticated:true,...access}).map(slot=>slot.key);
  assert.deepEqual(keys('admin',{admin:true}),['workspace','qa-bank','billing','support','enrichment','consultation']);
  assert.deepEqual(keys('specialist',{specialist:true}),['workspace','qa-bank','enrichment']);
  assert.deepEqual(keys('hr',{hr:true}),['workspace','qa-bank']);
  assert.deepEqual(keys('admin',{specialist:true}),[]);
  assert.match(web('src/ui/role-workspace.tsx'),/slots\.map\(\(\{key,title,icon:Glyph\}\)/);
});

test('new panels share wrapping spacing and contain horizontal scroll only in the ledger table',()=>{
  assert.match(panelStyles.root,/min-w-0/);
  assert.match(panelStyles.root,/max-w-full/);
  assert.match(panelStyles.root,/wrap-anywhere/);
  assert.match(panelStyles.navButton,/min-h-11/);
  for(const name of ['ledger-panel','qa-bank-panel','assessment-hub-panel','billing-panel','support-panel','enrichment-panel']){
    const panel=web('src/ui/'+name+'.tsx');
    assert.match(panel,/panelStyles\./);
    assert.doesNotMatch(panel,/overflow-y-(?:auto|scroll)|h-screen|max-h-screen/);
    if(name!=='ledger-panel')assert.doesNotMatch(panel,/overflow-x-(?:auto|scroll)/);
  }
  assert.match(web('src/ui/ledger-panel.tsx'),/min-w-0 w-full max-w-full overflow-x-auto/);
});
