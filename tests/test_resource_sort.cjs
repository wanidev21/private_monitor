const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
const html=fs.readFileSync(path.join(__dirname,'../templates/dashboard.html'),'utf8');
const start=html.indexOf('function sortResourceItems(');
const end=html.indexOf('\nfunction renderResources()',start);
const sandbox={}; vm.createContext(sandbox);
vm.runInContext(html.slice(start,end)+'\nthis.sortItems=sortResourceItems;',sandbox);
const items=[{name:'pending',cpu:null,ram_mb:30},{name:'low',cpu:0,ram_mb:10},
             {name:'high',cpu:70,ram_mb:100},{name:'middle',cpu:20,ram_mb:50}];
const names=data=>Array.from(data,item=>item.name);
assert.deepEqual(names(sandbox.sortItems(items,'cpu','desc')),['high','middle','low','pending']);
assert.deepEqual(names(sandbox.sortItems(items,'cpu','asc')),['low','middle','high','pending']);
assert.deepEqual(names(sandbox.sortItems(items,'ram_mb','desc')),['high','middle','pending','low']);
assert.deepEqual(names(sandbox.sortItems(items,'ram_mb','asc')),['low','pending','middle','high']);
assert.equal(items[0].name,'pending','원본 배열은 변경하지 않음');
console.log('PASS: CPU/RAM ascending/descending; unknown values last; input preserved');
