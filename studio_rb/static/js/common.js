/* Utilitários compartilhados: API, formatação pt-BR, toasts */
(function () {
  const tokenMeta = document.querySelector('meta[name="csrf-token"]');
  const S = (window.S = { csrf: tokenMeta ? tokenMeta.content : '' });

  S.api = async function (method, url, body, opts = {}) {
    const init = { method, headers: { 'X-CSRF-Token': S.csrf }, credentials: 'same-origin' };
    if (body instanceof FormData) init.body = body;
    else if (body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(url, init); }
    catch (e) { throw Object.assign(new Error('Sem conexão com o servidor. Verifique a internet e tente de novo.'), { network: true }); }
    let data = {};
    try { data = await res.json(); } catch (e) { /* resposta sem corpo */ }
    if (res.status === 401 && !opts.noRedirect && data.code === 'auth') { location.href = '/login'; throw new Error(data.error); }
    if (!res.ok) throw Object.assign(new Error(data.error || 'Erro inesperado.'), { status: res.status, data });
    return data;
  };
  ['get', 'post', 'put', 'delete'].forEach(m => (S[m] = (u, b, o) => S.api(m.toUpperCase(), u, b, o)));

  // ---- formatação ----
  const brl = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' });
  S.money = c => brl.format((c || 0) / 100).replace(/ /g, ' ');
  S.date = iso => (iso ? iso.slice(8, 10) + '/' + iso.slice(5, 7) + '/' + iso.slice(0, 4) : '');
  S.dateShort = iso => (iso ? iso.slice(8, 10) + '/' + iso.slice(5, 7) : '');
  S.weekday = iso => {
    const [y, m, d] = iso.split('-').map(Number);
    return ['dom', 'seg', 'ter', 'qua', 'qui', 'sex', 'sáb'][new Date(y, m - 1, d).getDay()];
  };
  S.phone = p => {
    p = String(p || '');
    return p.length === 11 ? `(${p.slice(0, 2)}) ${p.slice(2, 7)}-${p.slice(7)}` : p.length === 10 ? `(${p.slice(0, 2)}) ${p.slice(2, 6)}-${p.slice(6)}` : p;
  };
  S.esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  // "110", "110,5", "1.234,56" → centavos (null se vazio/inválido)
  S.parseMoney = txt => {
    txt = String(txt ?? '').trim().replace(/[R$\s]/g, '');
    if (!txt) return null;
    if (txt.includes(',')) txt = txt.replace(/\./g, '').replace(',', '.');
    else if ((txt.match(/\./g) || []).length > 1) txt = txt.replace(/\./g, '');
    const n = Number(txt);
    return Number.isFinite(n) && n >= 0 ? Math.round(n * 100) : null;
  };
  S.moneyInput = c => (c == null ? '' : (c / 100).toFixed(2).replace('.', ','));
  S.statusLabel = { pending: 'Pendente', confirmed: 'Confirmado', completed: 'Concluído', cancelled: 'Cancelado' };
  S.badge = st => `<span class="badge ${st}">${S.statusLabel[st]}</span>`;
  S.todayISO = () => new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Sao_Paulo' }).format(new Date());

  S.toast = (msg, err) => {
    const el = document.createElement('div');
    el.className = 'toast' + (err ? ' err' : '');
    el.textContent = msg;
    document.getElementById('toasts').appendChild(el);
    setTimeout(() => el.remove(), err ? 6000 : 3200);
  };

  // mostrar/ocultar senha
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-toggle-pw]');
    if (!b) return;
    const input = b.parentElement.querySelector('input');
    input.type = input.type === 'password' ? 'text' : 'password';
    b.setAttribute('aria-label', input.type === 'password' ? 'Mostrar senha' : 'Ocultar senha');
  });
})();
