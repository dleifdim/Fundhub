/* คำนวณผลตอบแทน 1 ปีล่าสุดของทุกชนิดหน่วยไว้ให้หน้าค้นหา -> site/data/ret1.js
   ใช้ฟังก์ชันจาก site/index.html ตรงๆ (ret1Now และตัวที่มันเรียก) ไม่เขียนสูตรซ้ำ หน้ากองกับหน้าค้นหาจึงได้เลขเดียวกันเสมอ
   รันตอนเผยแพร่เว็บ หลังมี site/data ครบ: node tools/build_ret1.js [โฟลเดอร์ site]
   ผิดพลาด: จบด้วย error และไม่เขียนไฟล์ หน้าค้นหาจะกลับไปใช้ค่าจาก Factsheet และบอกไว้ในหน้า */
const fs = require('fs'), path = require('path'), vm = require('vm');
const SITE = path.resolve(process.argv[2] || path.join(__dirname, '..', 'site'));
const OUT = path.join(SITE, 'data', 'ret1.js'), MIN = 2000;
const read = (p) => fs.readFileSync(path.join(SITE, p), 'utf8');
const FNS = ['bucketOf', 'navStale', 'silentDrop', 'navAt', 'divRoot', 'simSeries', 'divAdj', 'divGaps', 'silentPaid', 'divState', 'navSeries', 'sibsOf', 'classStart', 'accRefs', 'xdOf', 'ret1Now'];
const VARS = ['isUsd', 'DIV_FROM', 'amcDiv', 'histOf', 'SIBMAP', 'R1K'];

function pick(html) {
  const L = html.split('\n'), out = [];
  const one = (re, name) => { const i = L.findIndex((x) => re.test(x)); if (i < 0) throw new Error(`ไม่พบ ${name} ใน index.html`); return i; };
  for (const n of VARS) out.push(L[one(new RegExp(`^(const|let) ${n} = `), n)]);
  for (const n of FNS) {
    const i = one(new RegExp(`^function ${n}\\(`), n); let j = i;
    if (!/\}\s*(\/\/.*)?$/.test(L[i])) while (L[++j] !== '}') if (j >= L.length) throw new Error(`หาจุดจบของ ${n} ไม่เจอ`);
    out.push(L.slice(i, j + 1).join('\n'));
  }
  out.push(L[one(/^const addAmcDiv = /, 'addAmcDiv')]);
  return out.join('\n');
}

fs.rmSync(OUT, { force: true });   // กันเลขชุดเก่าค้างอยู่กับข้อมูลชุดใหม่
const ctx = vm.createContext({ console }); vm.runInContext('var window = globalThis; window.__HIST = {}; let META, funds = [], byCode = new Map();', ctx);
vm.runInContext(pick(read('index.html')), ctx);
vm.runInContext('window.FUND_HISTORY = (b, d) => { addAmcDiv(d); window.__HIST[b] = d; };', ctx);
if (fs.existsSync(path.join(SITE, 'dividends/amc.js'))) vm.runInContext(read('dividends/amc.js'), ctx);
vm.runInContext(read('data/fund_index.js'), ctx);
for (const f of fs.readdirSync(path.join(SITE, 'data/history')).filter((x) => x.endsWith('.js'))) vm.runInContext(read('data/history/' + f), ctx);
const res = JSON.parse(vm.runInContext(`(() => {
  META = window.FUND_INDEX.meta; const c = Object.fromEntries(META.cols.map((k, i) => [k, i]));
  funds = window.FUND_INDEX.rows.map((r) => ({ code: r[c.code], proj: r[c.proj_id], type: r[c.type], div: r[c.div] || '', ipo: !!r[c.ipo], nav: !!r[c.nav] }));
  byCode = new Map(funds.map((f) => [f.code, f]));
  const out = {}, n = {};
  for (const f of funds) { const w = f.nav && ret1Now(f); if (!w || !Number.isFinite(w.v)) continue; out[f.code] = [+w.v.toFixed(2), w.end, R1K.indexOf(w.k)]; n[w.k] = (n[w.k] || 0) + 1; }
  return JSON.stringify({ out, n });
})()`, ctx));
const total = Object.keys(res.out).length;
if (total < MIN) { console.log(`::error::ผลตอบแทน 1 ปีคำนวณได้แค่ ${total} ชนิดหน่วย (ควรเกิน ${MIN})`); process.exit(1); }
fs.writeFileSync(OUT, 'window.FUND_RET1 = ' + JSON.stringify({ r: res.out }) + ';\n');
console.log(`ผลตอบแทน 1 ปี: ${total} ชนิดหน่วย`, JSON.stringify(res.n));
