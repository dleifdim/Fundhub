/* อ่านวันหยุดกอง KKP จากหน้า https://am.kkpfg.com/th/fund/calendar ที่เปิดในเบราว์เซอร์และกดยอมรับคำเตือนแล้ว
   1) เลื่อนปฏิทินไปเดือน ม.ค. ของปีที่ต้องการก่อน เว็บจะส่งวันหยุดของปีก่อนหน้านั้นสองปีจนถึงสิ้นปีนั้น
   2) รันไฟล์นี้ในหน้า แล้วเรียก kkpCollect(codes) codes = รหัสกอง เช่น ['KKP US500-H'] (ชุดเดิมอยู่ใน manual_holidays/KKP.json)
   3) รอจน kkpState.done แล้วเอาข้อความจาก kkpRows('YYYY-MM-DD') ไปบันทึกเป็นไฟล์ และรัน python build_holidays.py --import ไฟล์
   เปลี่ยนกองผ่านช่องเลือกของหน้าเองทีละกอง และหยุดทันทีเมื่อเว็บตอบผิดปกติ (kkpState.bad) อย่าเร่งให้เร็วขึ้น */
window.kkpState = { rows: {}, bad: [], i: 0, done: false };
jQuery(document).ajaxComplete((e, x, s) => {
  const m = /GetFundCalendar.*fundId=(\d+)/.exec(s.url);
  if (!m) return;
  try {
    if (x.status !== 200) throw x.status;
    kkpState.rows[m[1]] = (JSON.parse(x.responseText).Data || []).filter((h) => /^(FIF)?HOLIDAY$/.test(h.dateType)).map((h) =>
      [new Date(+/\d+/.exec(h.atDate)[0] + 7 * 3600e3).toISOString().slice(0, 10), h.dateType, (h.remark || '').trim(), (h.dateName || '').trim()].join('|'));
  } catch (err) { kkpState.bad.push([m[1], String(err)]); }
});
window.kkpCollect = async (codes) => {
  const st = kkpState, sel = document.querySelector('#fund'), wait = (ms) => new Promise((r) => setTimeout(r, ms));
  st.ids = codes.map((c) => [c, [...sel.options].find((o) => o.text.trim() === c)?.value]);
  st.missing = st.ids.filter((x) => !x[1]).map((x) => x[0]);
  for (st.i = 0; st.i < st.ids.length; st.i++) {
    const id = st.ids[st.i][1];
    if (!id) continue;
    delete st.rows[id];
    jQuery(sel).val(id).trigger('change');
    for (const t0 = Date.now(); !st.rows[id]; await wait(500)) {
      if (st.bad.length) return;
      if (Date.now() - t0 > 60000) { st.bad.push([id, 'timeout']); return; }
    }
    await wait(2000);
  }
  st.done = true;
};
window.kkpRows = (from) => kkpState.ids.flatMap(([c, id]) => (kkpState.rows[id] || []).filter((r) => r >= from).map((r) => c + '|' + r)).join('\n');
