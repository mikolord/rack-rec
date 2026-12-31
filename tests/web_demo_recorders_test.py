"""Exercise the browser-local demo preference and its one-time server migration."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DemoRecordersTest(unittest.TestCase):
    def test_server_default_and_manual_choice(self):
        script = r'''
const fs = require('fs');
const vm = require('vm');
const babel = require('./web/node_modules/@babel/core');
const source = fs.readFileSync('web/src/39_demo.jsx', 'utf8');
const js = babel.transformSync(source, { presets: ['./web/node_modules/@babel/preset-react'] }).code;
const values = { rr_demo_recorders: '0', rr_mobile_view: 'classic', rr_mobile_recorder: 'demo:home' };
let changes = 0;
const ctx = { extCss: () => {}, lsGet: (k, d) => values[k] === undefined ? d : values[k], lsSet: (k, v) => { values[k] = v; }, window: { dispatchEvent: () => changes++ }, Event: function () {} };
vm.createContext(ctx);
vm.runInContext(js, ctx);
function assert(value, message) { if (!value) throw new Error(message); }
assert(ctx.demoRecordersEnabled({demoRecorders: true}), 'server default');
assert(values.rr_mobile_view === 'tiles', 'classic migrates to tiles');
assert(values.rr_mobile_recorder === 'local', 'real recorder remains first');
ctx.setDemoRecordersEnabled({demoRecorders: true}, false);
assert(!ctx.demoRecordersEnabled({demoRecorders: true}), 'manual disable persists');
ctx.setDemoRecordersEnabled({demoRecorders: true}, true);
assert(ctx.demoRecordersEnabled({demoRecorders: true}) && changes === 2, 'setter notifies');
assert(ctx.demoRecordersEnabled({}), 'missing server flag preserves preference');
assert(!ctx.demoRecordersEnabled({demoRecorders: false}), 'server withdrawal disables automatic demos');
assert(values.rr_demo_server_seen === '0', 'server withdrawal resets marker');
ctx.setDemoRecordersEnabled({demoRecorders: false}, true);
assert(ctx.demoRecordersEnabled({demoRecorders: false}), 'manual enable remains available');
assert(ctx.demoRecordersEnabled({demoRecorders: true}), 'later server offer works again');
const demos = ctx.vioraDemoRecorders();
assert(demos.map(d => d.id).join(',') === 'home,office,coffee', 'three stable identifiers');
assert(demos.reduce((n, d) => n + d.cameras.length, 0) === 12, 'twelve cameras');
'''
        subprocess.run(['node', '-e', script], cwd=ROOT, check=True)


if __name__ == '__main__':
    unittest.main()
