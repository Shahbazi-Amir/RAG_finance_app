import assert from 'node:assert/strict';
import test from 'node:test';
import {responseFeatureEnabled,responseSeconds} from '../../../apps/web/src/ui/response-display.ts';

test('response flags default on and accept false or zero',()=>{
  assert.equal(responseFeatureEnabled(undefined),true);
  assert.equal(responseFeatureEnabled('true'),true);
  assert.equal(responseFeatureEnabled(' FALSE '),false);
  assert.equal(responseFeatureEnabled('0'),false);
  assert.equal(responseSeconds(4800),'۴٫۸ ثانیه');
});
