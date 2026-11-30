const KEY = 'e02-approvals-' + PACKET_ID;
function load(){ try { return JSON.parse(localStorage.getItem(KEY) || '{}'); } catch(e){ return {}; } }
function save(s){ try { localStorage.setItem(KEY, JSON.stringify(s)); } catch(e){} }
let state = load();
function refresh(){
  const items = [...document.querySelectorAll('.item')];
  const n = items.length;
  const done = items.filter(sec => {
    const s = state[sec.dataset.unit] || {};
    return (sec.dataset.required || 'decision').split(',').every(f => s[f]);
  }).length;
  document.getElementById('progress').textContent = done + ' / ' + n + ' decided';
}
document.querySelectorAll('.item').forEach(sec => {
  const uid = sec.dataset.unit, s = state[uid] || {};
  sec.querySelectorAll('input[type=radio]').forEach(r => {
    const field = r.dataset.field || 'decision';
    if (r.value === s[field]) r.checked = true;
    r.addEventListener('change', () => { state[uid] = {...(state[uid]||{}), [field]: r.value}; save(state); refresh(); });
  });
  const t = sec.querySelector('textarea'); t.value = s.note || '';
  t.addEventListener('input', () => { state[uid] = {...(state[uid]||{}), note: t.value}; save(state); });
});
document.getElementById('download').addEventListener('click', () => {
  const blob = new Blob([JSON.stringify({packet_id: PACKET_ID, decisions: state}, null, 2)], {type: 'application/json'});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'approvals.json'; a.click();
});
document.getElementById('import').addEventListener('change', ev => {
  const f = ev.target.files[0]; if (!f) return;
  f.text().then(t => { state = JSON.parse(t).decisions || {}; save(state); location.reload(); });
});
refresh();
