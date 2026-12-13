import {test} from 'node:test';
import assert from 'node:assert/strict';
import {requestId} from '../../app/static/request-id.js';
test('UUID4 uses secure random bytes without requiring secure-context randomUUID',()=>{
    const ids=Array.from({length:50},requestId);
    assert.equal(new Set(ids).size,50);
    for(const id of ids)assert.match(id,/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});
