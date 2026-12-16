import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source = readFileSync(new URL('../chart/waf-hop/files/gate.js', import.meta.url),'utf8')
    .replace("import fs from 'fs';", '').replace('export default { admitted };','admitted');
const id = '01234567-1234-5678-1234-0123456789ab';
const now = 123456789;
function check(local, shared) {
    const fs = { readFileSync(path) {
        const value = {'/run/hop-admitted':local, '/state/verified':shared}[path];
        if (value === undefined) throw Error('missing');
        return value;
    }};
    return vm.runInNewContext(source, {fs, Date: {now: () => now}})();
}
assert.equal(check(id, id+' '+now),'yes');
assert.equal(check(id, id+' '+(now-74999)),'yes');
for (const state of [undefined, '', 'other '+now, id+' NaN', id+' 1.23456789e8', id+' +123456789', id+' '+(now+1), id+' '+(now-75000)]) {
    assert.equal(check(id, state),'no');
}
assert.equal(check(undefined,id+' '+now),'no');
console.log('11 admission checks passed');
