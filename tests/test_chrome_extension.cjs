// 실제 확장 스크립트를 실행하되 Chrome 탭 조작은 가짜 탭으로 한정한다.
const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const path=require('node:path');
(async()=>{
  const base='http://127.0.0.1:18109';
  const key=(await (await fetch(base+'/api/session')).json()).key;
  const headers={'Content-Type':'application/json','X-PC-Monitor-Key':key};
  async function post(route,data) {
    const response=await fetch(base+route,{method:'POST',headers,body:JSON.stringify(data)});
    assert.equal(response.status,200,await response.clone().text());
    return response.json();
  }
  let tabs=[{id:101,title:'검수 A',url:'https://example.com/a',windowId:1,active:false},
            {id:102,title:'검수 B',url:'https://example.com/b',windowId:1,active:false}];
  const actions=[];
  const event={addListener(){}};
  const chrome={storage:{local:{get:async()=>({port:18109,token:key})}},
    runtime:{onMessage:event},alarms:{create(){},onAlarm:event},
    tabs:{query:async()=>tabs.map(t=>({...t})),get:async id=>({...tabs.find(t=>t.id===id)}),
      update:async(id,props)=>actions.push(['focus',id]),discard:async id=>actions.push(['discard',id]),
      remove:async id=>actions.push(['close',id]),onCreated:event,onRemoved:event,onUpdated:event},
    windows:{update:async id=>actions.push(['window',id])}};
  const context={chrome,fetch,AbortSignal,console,setInterval(){},Date};
  vm.createContext(context);
  let source=fs.readFileSync(path.join(__dirname,'../chrome_extension/background.js'),'utf8');
  source=source.replace(/\nsync\(\);\s*$/,'\n');
  vm.runInContext(source+'\nthis.testSync=sync;',context);
  assert.equal((await context.testSync()).ok,true);
  const snapshot=await (await fetch(base+'/api/browser')).json();
  assert.equal(snapshot.tabs.length,2);
  for(const action of ['focus','discard','close']) {
    await post('/api/browser/action',{id:101,url:tabs[0].url,action});
    assert.equal((await context.testSync()).ok,true);
    assert(actions.some(a=>a[0]===action && a[1]===101));
  }
  const count=actions.length;
  await post('/api/browser/action',{id:102,url:tabs[1].url,action:'close'});
  tabs[1].url='https://example.com/changed';
  await context.testSync();
  assert.equal(actions.length,count,'이동 후에는 이전 닫기 명령을 실행하면 안 됨');
  const result=await (await fetch(base+'/api/browser')).json();
  assert(result.results.at(-1).message.includes('취소'));
  const denied=await fetch(base+'/api/browser/commands',{headers:{'X-PC-Monitor-Key':'wrong'}});
  assert.equal(denied.status,403);
  console.log('PASS: extension snapshot, focus, discard, close, navigation protection, result acknowledgement, invalid key');
})().catch(error=>{console.error(error);process.exitCode=1;});
