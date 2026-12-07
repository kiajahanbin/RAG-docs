import {test} from 'node:test';
import assert from 'node:assert/strict';
import {matchingItems} from '../../app/static/evidence-match.mjs';
test('exact multi-item Persian match with Arabic variants',()=>{
 assert.deepEqual(matchingItems([{str:'قانون '},{str:'ماليات هاي مستقيم'}],'قانون مالیات‌های مستقیم'),[0,1]);
});
test('missing, short, repeated and numeric disagreements fail closed',()=>{
 for(const text of ['missing text','12','Synthetic evidence 13'])
  assert.deepEqual(matchingItems([{str:'Synthetic evidence 12'}],text),[]);
 assert.deepEqual(matchingItems([{str:'duplicate text duplicate text'}],'duplicate text'),[]);
});
test('no unrelated or partial item is highlighted',()=>{
 assert.deepEqual(matchingItems([{str:'before'},{str:'Synthetic evidence 12'},{str:'after'}],'Synthetic evidence 12'),[1]);
 assert.deepEqual(matchingItems([{str:'prefix Synthetic evidence 12 suffix'}],'Synthetic evidence 12'),[]);
});
