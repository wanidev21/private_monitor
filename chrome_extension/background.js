let busy = false;
async function sync() {
  if (busy) return {ok:false,error:'연결 중'};
  busy = true;
  try {
    const {port,token} = await chrome.storage.local.get(['port','token']);
    if (!token || !Number.isInteger(port) || port<1024 || port>65535) throw new Error('연결 설정 필요');
    const base = `http://127.0.0.1:${port}/api/browser/`;
    async function request(path, data) {
      const response = await fetch(base+path, {method:data === undefined ? 'GET':'POST',
        headers:data === undefined ? {'X-PC-Monitor-Key':token}
          : {'X-PC-Monitor-Key':token,'Content-Type':'application/json'},
        body:data === undefined ? undefined:JSON.stringify(data), signal:AbortSignal.timeout(5000)});
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      return response.json();
    }
    const tabs = (await chrome.tabs.query({})).filter(t => !t.incognito).map(t => ({
      id:t.id,title:t.title,url:t.url || t.pendingUrl || '',active:t.active,
      audible:t.audible,discarded:t.discarded,pinned:t.pinned}));
    await request('snapshot', {tabs});
    const commands = await request('commands');
    for (const c of commands) {
      let message;
      try {
        const tab = await chrome.tabs.get(c.id);
        if (c.expires*1000 < Date.now() || tab.url !== c.url) throw new Error('탭이 변경되어 취소');
        if (c.action === 'focus') {
          await chrome.tabs.update(c.id,{active:true}); await chrome.windows.update(tab.windowId,{focused:true});
        } else if (c.action === 'discard') {
          if (tab.active || tab.audible || tab.pinned) throw new Error('활성·재생·고정 탭 제외');
          await chrome.tabs.discard(c.id);
        } else if (c.action === 'close') await chrome.tabs.remove(c.id);
        else throw new Error('알 수 없는 명령');
        message = `${c.action}: ${tab.title || '탭'} — 완료`;
      } catch(e) { message = `${c.action}: ${e.message}`; }
      await request('result',{message});
    }
    return {ok:true};
  } catch(e) { return {ok:false,error:e.message}; }
  finally { busy=false; }
}
chrome.runtime.onMessage.addListener((msg,sender,reply) => {
  if (msg.type === 'sync') { sync().then(reply); return true; }
});
chrome.alarms.create('sync',{periodInMinutes:0.5});
chrome.alarms.onAlarm.addListener(() => sync());
chrome.tabs.onCreated.addListener(() => sync());
chrome.tabs.onRemoved.addListener(() => sync());
chrome.tabs.onUpdated.addListener(() => sync());
// 대시보드가 열려 있을 때 명령 지연을 줄임. 워커가 잠들면 알람이 다시 깨운다.
setInterval(sync, 5000);
sync();
