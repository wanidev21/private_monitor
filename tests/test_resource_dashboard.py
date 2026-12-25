"""자원 도구 UI와 확장 요청을 앱 실행 없이 Node의 가짜 DOM/API로 검증한다."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('node'), 'JavaScript 검증용 Node.js 없음')
class ResourceJavascriptTest(unittest.TestCase):
    def run_js(self, script):
        result = subprocess.run(['node', '-e', script], capture_output=True, text=True,
                                encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_toggle_visibility_polling_and_immediate_config_post(self):
        html = (ROOT / 'templates/dashboard.html').read_text(encoding='utf-8')
        controls = html[html.index('async function getKey()'):html.index('async function resourcePost')]
        browser = html[html.index('async function refreshBrowser()'):html.index("$('browser-panel').addEventListener")]
        resources = html[html.index('async function refreshResources()'):html.index("$('resource-panel').addEventListener")]
        self.run_js(r"""
const assert = require('node:assert/strict');
const nodes = new Map();
const $ = id => {
  if (!nodes.has(id)) nodes.set(id, {open: true, value: '', hidden: false,
    addEventListener(type, fn) { this[type] = fn; }});
  return nodes.get(id);
};
const panels = ['resource', 'browser', 'cleanup'].map(id => ({hidden: false,
  querySelector: () => $(id+'-panel')}));
const document = {hidden: false, querySelectorAll: () => panels};
let config = {resource_tools_enabled: false};
let timers = new Map(), next = 0, requests = [], errors = [];
const setInterval = (fn, ms) => { const id = ++next; timers.set(id, fn); return id; };
const clearInterval = id => timers.delete(id);
const SESSION_KEY = 'injected-key';
let browserBusy = false, resourceBusy = false;
async function fetch() { throw Error('disabled polling must not fetch'); }
async function postConfig(body) { requests.push(body); config = body; syncResourceTools(); }
function alertMessage(message) { errors.push(message); }
""" + controls + browser + resources + r"""
(async () => {
  syncResourceTools();
  assert(panels.every(p => p.hidden));
  assert.equal(timers.size, 0);
  assert.equal(await getKey(), SESSION_KEY);
  $('browser-panel').open = $('resource-panel').open = true;
  await refreshBrowser(); await refreshResources();
  const toggle = $('resource-tools-enabled');
  toggle.checked = true;
  await toggle.change({target: toggle});
  assert.deepEqual(requests, [{resource_tools_enabled: true}]);
  assert(panels.every(p => !p.hidden));
  assert.equal(timers.size, 2);
  syncResourceTools(); assert.equal(timers.size, 2);
  config = {resource_tools_enabled: false}; syncResourceTools();
  assert(panels.every(p => p.hidden)); assert.equal(timers.size, 0);
  assert.equal($('pair-value').hidden, true);
  assert.equal($('browser-panel').open, false);
  assert.equal($('resource-panel').open, false);
  postConfig = async () => {throw Error('save failed');};
  toggle.checked = true;
  await toggle.change({target: toggle});
  assert.equal(toggle.checked, false); assert.equal(toggle.disabled, false);
  assert.deepEqual(errors, ['save failed']);
})().catch(e => { console.error(e); process.exitCode = 1; });
""")
        self.assertIn('syncResourceTools();', html[html.index('async function refreshConfig()'):])

    def test_extension_get_has_no_content_type_and_keeps_key(self):
        source = (ROOT / 'chrome_extension/background.js').read_text(encoding='utf-8')
        self.run_js(r"""
const assert = require('node:assert/strict');
let requests = [];
const event = {addListener() {}};
const chrome = {
  storage: {local: {get: async () => ({port:18099,token:'key'})}},
  tabs: {query: async () => [], onCreated:event, onRemoved:event, onUpdated:event},
  alarms: {create(){}, onAlarm:event}, runtime:{onMessage:event}
};
const setInterval = () => {};
async function fetch(url, options) {
  requests.push(options);
  return {ok: true, json: async () => url.endsWith('commands') ? [] : {ok:true}};
}
""" + source + r"""
setImmediate(() => {
  assert.equal(requests.length, 2);
  const [post, get] = requests;
  assert.equal(post.method, 'POST');
  assert.equal(post.headers['Content-Type'], 'application/json');
  assert.equal(get.method, 'GET');
  assert.equal(get.headers['Content-Type'], undefined);
  assert.equal(get.body, undefined);
  assert.equal(get.headers['X-PC-Monitor-Key'], 'key');
});
""")
