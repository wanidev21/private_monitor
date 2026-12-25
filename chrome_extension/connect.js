chrome.storage.local.get(['port','token']).then(data => {
  document.querySelector('#port').value = data.port || 18099;
  document.querySelector('#token').value = data.token || '';
});
document.querySelector('#save').onclick = async () => {
  const port = Number(document.querySelector('#port').value);
  const token = document.querySelector('#token').value.trim();
  if (!Number.isInteger(port) || port<1024 || port>65535 || !token) return;
  await chrome.storage.local.set({port,token});
  const result = await chrome.runtime.sendMessage({type:'sync'});
  document.querySelector('#status').textContent = result?.ok ? '연결 완료' : '연결 실패: '+(result?.error || '앱 확인');
};
document.querySelector('#stop').onclick = async () => {
  await chrome.storage.local.remove('token'); document.querySelector('#status').textContent = '연결 해제됨';
};
