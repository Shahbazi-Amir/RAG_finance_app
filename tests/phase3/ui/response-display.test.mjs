import assert from 'node:assert/strict';
import test from 'node:test';
import {readResponseDisplaySettings,responseSeconds,trackResponseWaiting} from '../../../apps/web/src/ui/response-display.ts';

test('runtime response flags are independent and default to hidden',()=>{
  assert.deepEqual(readResponseDisplaySettings(),{
    showCitations:false,showDuration:false,stageSeconds:[0,6,16,30],
  });
  for(const [citations,duration] of [[true,false],[false,true],[true,true],[false,false]]){
    assert.deepEqual(readResponseDisplaySettings({
      UI_SHOW_RESPONSE_CITATIONS:String(citations),UI_SHOW_RESPONSE_DURATION:String(duration),
    }),{showCitations:citations,showDuration:duration,stageSeconds:[0,6,16,30]});
  }
  assert.equal(responseSeconds(47500),'۴۷٫۵ ثانیه');
});

test('runtime stages accept four increasing thresholds starting at zero',()=>{
  assert.deepEqual(readResponseDisplaySettings({UI_WAITING_STAGE_SECONDS:'0, 1.5, 3, 5'}).stageSeconds,[0,1.5,3,5]);
  for(const invalid of ['','1,6,16,30','0,6,6,30','0,6,16','0,,16,30','0,6,16,Infinity','0,6,16,2147484']){
    assert.deepEqual(readResponseDisplaySettings({UI_WAITING_STAGE_SECONDS:invalid}).stageSeconds,[0,6,16,30]);
  }
});

test('waiting changes at 6, 16 and 30 seconds and stays on the last stage',({mock})=>{
  mock.timers.enable({apis:['Date','setTimeout'],now:10000});
  const labels=[];
  const stop=trackResponseWaiting(Date.now(),readResponseDisplaySettings().stageSeconds,label=>labels.push(label));
  assert.deepEqual(labels,['در حال بررسی سؤال']);
  for(const [delay,label] of [
    [6000,'جمع‌آوری منابع معتبر'],
    [10000,'جمع‌بندی پاسخ'],
    [14000,'آماده‌سازی برای ارائه'],
  ]){
    mock.timers.tick(delay-1);
    assert.notEqual(labels.at(-1),label);
    mock.timers.tick(1);
    assert.equal(labels.at(-1),label);
  }
  mock.timers.tick(60000);
  assert.equal(labels.length,4);
  stop();
});

test('custom stages drive transitions and cleanup stops a wait before the reply deadline',({mock})=>{
  mock.timers.enable({apis:['Date','setTimeout'],now:10000});
  const labels=[];
  const {stageSeconds}=readResponseDisplaySettings({UI_WAITING_STAGE_SECONDS:'0,1.5,3,5'});
  const stop=trackResponseWaiting(Date.now()-1250,stageSeconds,label=>labels.push(label));
  mock.timers.tick(250);
  stop();
  mock.timers.tick(10000);
  assert.deepEqual(labels,['در حال بررسی سؤال','جمع‌آوری منابع معتبر']);
});
