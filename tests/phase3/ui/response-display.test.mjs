import assert from 'node:assert/strict';
import test from 'node:test';
import {responseFeatureEnabled,responseSeconds,trackResponseWaiting} from '../../../apps/web/src/ui/response-display.ts';

test('response flags default on and accept false or zero',()=>{
  assert.equal(responseFeatureEnabled(undefined),true);
  assert.equal(responseFeatureEnabled('true'),true);
  assert.equal(responseFeatureEnabled(' FALSE '),false);
  assert.equal(responseFeatureEnabled('0'),false);
  assert.equal(responseSeconds(4800),'۴٫۸ ثانیه');
});

test('waiting changes at 2, 5 and 8.5 seconds and stays on the last stage',({mock})=>{
  mock.timers.enable({apis:['Date','setTimeout'],now:10000});
  const labels=[];
  const stop=trackResponseWaiting(Date.now(),label=>labels.push(label));
  assert.deepEqual(labels,['در حال بررسی سؤال']);
  for(const [delay,label] of [
    [2000,'جمع‌آوری منابع معتبر'],
    [3000,'جمع‌بندی پاسخ'],
    [3500,'آماده‌سازی برای ارائه'],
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

test('a resumed wait starts at the current stage and cleanup cancels all remaining updates',({mock})=>{
  mock.timers.enable({apis:['Date','setTimeout'],now:10000});
  const labels=[];
  const stop=trackResponseWaiting(Date.now()-2250,label=>labels.push(label));
  stop();
  mock.timers.tick(10000);
  assert.deepEqual(labels,['جمع‌آوری منابع معتبر']);
});
