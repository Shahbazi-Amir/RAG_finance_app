import assert from 'node:assert/strict';
import test from 'node:test';
import {decodeCoachCards} from '../../apps/web/src/history/client.ts';
import {forwardHistoryProxy} from '../../apps/web/src/history/proxy.ts';

test('card data is independently validated and accepts only internal destinations', () => {
  const valid = {kind:'navigate',target:'actions',title:'برنامه اقدام'};
  assert.deepEqual(decodeCoachCards([valid,{...valid,target:'https://example.invalid'},
    {...valid,title:'fake\u202e'},null]),[valid]);
  assert.deepEqual(decodeCoachCards(Array(5).fill(valid)),[]);
  assert.deepEqual(decodeCoachCards('{"kind":"navigate"'),[]);
});

test('coach endpoints cannot fall back to legacy History and other verbs stay unavailable', async () => {
  for (const [parts,method] of [[['profile'],'GET'],[['assessments','draft'],'PUT'],
    [['actions','a'.repeat(32)],'PATCH'],[['actions','bad'],'PATCH'],[['actions'],'DELETE']]) {
    const response = await forwardHistoryProxy(new Request('http://127.0.0.1/api/history/'+parts.join('/'),
      {method}),parts);
    assert.equal(response.status,404);
  }
});
