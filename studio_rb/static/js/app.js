/* Studio RB — painel (SPA simples com rotas por hash). Todos os dados vêm da API/banco. */
(function () {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = S.esc;
  const view = $('#view');
  let session = null;
  let currentRoute = null;
  let routeToken = 0;

  const TITLES = { dashboard: 'Dashboard', agendamentos: 'Agendamentos', procedimentos: 'Procedimentos', clientes: 'Clientes', financeiro: 'Financeiro', configuracoes: 'Configurações' };

  // ---------- modal ----------
  function modal(html, { onClose } = {}) {
    const root = $('#modal-root');
    root.innerHTML = `<div class="modal-bg" role="dialog" aria-modal="true"><div class="modal">${html}</div></div>`;
    const bg = $('.modal-bg', root);
    const close = () => { root.innerHTML = ''; document.removeEventListener('keydown', onKey); onClose && onClose(); };
    const onKey = e => { if (e.key === 'Escape') close(); };
    document.addEventListener('keydown', onKey);
    bg.addEventListener('mousedown', e => { if (e.target === bg) close(); });
    $$('[data-close]', root).forEach(b => b.addEventListener('click', close));
    const first = $('input:not([type=hidden]),select,textarea', root);
    if (first) setTimeout(() => first.focus(), 30);
    return { el: $('.modal', root), close };
  }
  function confirmBox(title, text, okLabel = 'Confirmar', danger = false) {
    return new Promise(res => {
      const m = modal(`<h2>${esc(title)}</h2><p class="muted">${text}</p>
        <div class="foot"><button class="btn" data-close>Voltar</button><button class="btn ${danger ? 'danger' : 'primary'}" id="cf-ok">${esc(okLabel)}</button></div>`, { onClose: () => res(false) });
      $('#cf-ok', m.el).onclick = () => { res(true); m.close(); };
    });
  }
  function fieldError(form, name, msg) {
    $$('.field-error', form).forEach(e => e.remove());
    $$('.field.invalid', form).forEach(e => e.classList.remove('invalid'));
    const input = form.elements[name];
    if (!input) return false;
    const f = input.closest('.field') || input.parentElement;
    f.classList.add('invalid');
    const p = document.createElement('p'); p.className = 'field-error'; p.textContent = msg; f.appendChild(p);
    input.focus();
    return true;
  }
  const clearErrors = form => { $$('.field-error', form).forEach(e => e.remove()); $$('.field.invalid', form).forEach(e => e.classList.remove('invalid')); };
  const loading = () => (view.innerHTML = '<div class="loading"><span class="spin"></span> Carregando…</div>');
  const failView = (e, retry) => {
    view.innerHTML = `<div class="card"><div class="empty">${esc(e.message)}<br><br><button class="btn" id="retry">Tentar novamente</button></div></div>`;
    $('#retry').onclick = retry;
  };

  // ---------- roteamento ----------
  const routes = { dashboard: vDashboard, agendamentos: vAppointments, procedimentos: vProcedures, clientes: vClients, financeiro: vFinance, configuracoes: vSettings };
  async function route() {
    const name = (location.hash.replace(/^#\/?/, '').split('?')[0]) || 'dashboard';
    const fn = routes[name] || vDashboard;
    currentRoute = routes[name] ? name : 'dashboard';
    $$('#nav a').forEach(a => a.classList.toggle('active', a.dataset.route === currentRoute));
    $('#topbar-title').textContent = TITLES[currentRoute];
    document.title = `${TITLES[currentRoute]} — ${session.studio_name}`;
    closeMenu();
    const token = ++routeToken;
    loading();
    try { await fn(() => token === routeToken); } catch (e) { if (token === routeToken) failView(e, route); }
    window.scrollTo(0, 0);
  }
  const closeMenu = () => { $('#sidebar').classList.remove('open'); $('#scrim').classList.remove('show'); };
  $('#menu-btn').onclick = () => { $('#sidebar').classList.add('open'); $('#scrim').classList.add('show'); };
  $('#scrim').onclick = closeMenu;
  $('#logout').onclick = async () => { try { await S.post('/api/logout'); } catch (e) { /* segue */ } location.href = '/login'; };
  window.addEventListener('hashchange', route);

  // ---------- componentes ----------
  function apptItem(a, { actions = true } = {}) {
    const open = a.status === 'pending' || a.status === 'confirmed';
    const price = a.status === 'completed' ? S.money(a.received_cents) : S.money(a.price_cents);
    return `<div class="item" data-id="${a.id}">
      <div class="when"><b>${S.dateShort(a.scheduled_date)}</b><small>${S.weekday(a.scheduled_date)} · ${a.scheduled_time}</small></div>
      <div class="main"><b>${esc(a.client_name)}</b>
        <small>${esc(a.procedure_name)}${a.kind === 'maintenance' ? ' (manutenção)' : ''} · ${a.duration_min} min · ${price}</small></div>
      <div class="side">${S.badge(a.status)}${actions ? `
        ${a.status === 'pending' ? `<button class="btn sm" data-act="confirm">Confirmar</button>` : ''}
        ${open ? `<button class="btn sm ok" data-act="complete">Concluir</button><button class="btn sm danger" data-act="cancel">Cancelar</button>` : ''}
        ${a.status === 'cancelled' ? `<button class="btn sm" data-act="reopen">Reabrir</button>` : ''}
        <button class="btn sm" data-act="details">Detalhes</button>` : ''}
      </div></div>`;
  }

  // ---------- dashboard ----------
  async function vDashboard(alive) {
    const d = await S.get('/api/dashboard');
    if (!alive()) return;
    view.innerHTML = `
      <div class="page-head"><div><p class="eyebrow">Studio RB</p><h1>Olá, ${esc(session.user.name.split(' ')[0])}</h1>
        <p>Organize sua rotina, acompanhe os atendimentos e gerencie todo o studio em um só lugar.</p></div>
        <div class="actions"><button class="btn primary" id="new-appt">+ Novo agendamento</button></div></div>
      <div class="stats">
        <div class="stat"><b>${d.pending}</b><span>Pendentes</span></div>
        <div class="stat"><b>${d.confirmed}</b><span>Confirmados</span></div>
        <div class="stat"><b>${d.today}</b><span>Hoje</span></div>
        <div class="stat"><b>${d.total}</b><span>Total</span></div>
      </div>
      <div class="card"><h2 class="serif">Próximos agendamentos</h2>
        <div class="list" id="up">${d.upcoming.length ? d.upcoming.map(a => apptItem({ ...a, duration_min: 0 }, { actions: false }).replace(' · 0 min', '')).join('') : '<div class="empty">Nenhum agendamento futuro. Clique em “Novo agendamento” para começar.</div>'}</div>
        ${d.upcoming.length ? '<p style="margin:1rem 0 0"><a href="#/agendamentos">Ver todos os agendamentos →</a></p>' : ''}</div>
      <div class="card"><p class="eyebrow">Este mês</p><h2 class="serif" style="margin:0">${S.money(d.month_total_cents)}
        <small style="font-family:var(--sans);font-size:.85rem"> em ${d.month_count} atendimento(s) concluído(s)</small></h2></div>`;
    $('#new-appt').onclick = () => apptForm(null, () => route());
  }

  // ---------- agendamentos ----------
  let apptFilters = { status: '', when: 'upcoming', q: '' };
  async function vAppointments(alive) {
    view.innerHTML = `
      <div class="page-head"><div><p class="eyebrow">Agenda</p><h1>Agendamentos</h1><p>Cadastre e acompanhe todos os atendimentos.</p></div>
        <div class="actions"><button class="btn primary" id="new-appt">+ Novo agendamento</button></div></div>
      <div class="toolbar">
        <input class="grow" type="search" id="f-q" placeholder="Buscar cliente, telefone ou procedimento" value="${esc(apptFilters.q)}">
        <select id="f-when"><option value="upcoming">Hoje em diante</option><option value="today">Somente hoje</option><option value="past">Anteriores</option><option value="">Todos</option></select>
        <select id="f-status"><option value="">Todos os status</option>${Object.entries(S.statusLabel).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}</select>
      </div>
      <div class="list" id="alist"></div>`;
    $('#f-when').value = apptFilters.when; $('#f-status').value = apptFilters.status;
    const load = async () => {
      const p = new URLSearchParams();
      if (apptFilters.status) p.set('status', apptFilters.status);
      if (apptFilters.when) p.set('when', apptFilters.when);
      if (apptFilters.q) p.set('q', apptFilters.q);
      p.set('order', apptFilters.when === 'past' || !apptFilters.when ? 'desc' : 'asc');
      const box = $('#alist');
      try {
        const r = await S.get('/api/appointments?' + p);
        if (!alive() || !box) return;
        box.innerHTML = r.items.length ? r.items.map(a => apptItem(a)).join('') + (r.total > r.items.length ? `<p class="muted">Mostrando ${r.items.length} de ${r.total}. Refine a busca.</p>` : '')
          : '<div class="empty">Nenhum agendamento encontrado.</div>';
        box._items = Object.fromEntries(r.items.map(a => [a.id, a]));
      } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
    };
    let t; $('#f-q').oninput = e => { apptFilters.q = e.target.value.trim(); clearTimeout(t); t = setTimeout(load, 250); };
    $('#f-when').onchange = e => { apptFilters.when = e.target.value; load(); };
    $('#f-status').onchange = e => { apptFilters.status = e.target.value; load(); };
    $('#new-appt').onclick = () => apptForm(null, load);
    $('#alist').addEventListener('click', e => {
      const b = e.target.closest('[data-act]'); if (!b) return;
      const a = $('#alist')._items[b.closest('.item').dataset.id];
      apptAction(b.dataset.act, a, load, b);
    });
    await load();
  }

  async function apptAction(act, a, done, btn) {
    try {
      if (act === 'details') return apptDetails(a, done);
      if (act === 'confirm') { btn.disabled = true; await S.post(`/api/appointments/${a.id}/confirm`); S.toast('Agendamento confirmado.'); }
      else if (act === 'reopen') { btn.disabled = true; await S.post(`/api/appointments/${a.id}/reopen`); S.toast('Agendamento reaberto como pendente.'); }
      else if (act === 'cancel') {
        const m = modal(`<h2>Cancelar atendimento</h2><p class="muted">${esc(a.client_name)} — ${esc(a.procedure_name)}, ${S.date(a.scheduled_date)} às ${a.scheduled_time}.<br>Ele continuará no histórico, mas não gera faturamento.</p>
          <label class="field"><span>Motivo (opcional)</span><input id="reason" maxlength="300"></label>
          <div class="foot"><button class="btn" data-close>Voltar</button><button class="btn danger" id="ok">Cancelar atendimento</button></div>`);
        $('#ok', m.el).onclick = async function () {
          this.disabled = true;
          try { await S.post(`/api/appointments/${a.id}/cancel`, { reason: $('#reason', m.el).value }); m.close(); S.toast('Agendamento cancelado.'); done(); }
          catch (e) { this.disabled = false; S.toast(e.message, true); if (e.status === 409) { m.close(); done(); } }
        };
        return;
      } else if (act === 'complete') {
        const m = modal(`<h2>Concluir atendimento</h2><p class="muted">${esc(a.client_name)} — ${esc(a.procedure_name)}<br>Será contabilizado no financeiro pela data de conclusão.</p>
          <form id="cf" novalidate><div class="row2 keep"><label class="field"><span>Valor recebido</span><div class="money"><input name="received" inputmode="decimal" value="${S.moneyInput(a.price_cents)}"></div></label>
          <label class="field"><span>Data da conclusão</span><input type="date" name="date" value="${S.todayISO()}" max="${S.todayISO()}"></label></div>
          <p class="hint">Valor combinado: ${S.money(a.price_cents)}. Ajuste se a cliente pagou outro valor.</p>
          <div class="foot"><button type="button" class="btn" data-close>Voltar</button><button class="btn primary" type="submit">Concluir</button></div></form>`);
        $('#cf', m.el).onsubmit = async function (e) {
          e.preventDefault(); clearErrors(this);
          const cents = S.parseMoney(this.received.value);
          if (cents === null) return fieldError(this, 'received', 'Informe um valor válido.');
          if (!this.date.value) return fieldError(this, 'date', 'Informe a data.');
          const sub = $('[type=submit]', this); sub.disabled = true;
          try { await S.post(`/api/appointments/${a.id}/complete`, { received_cents: cents, completed_date: this.date.value }); m.close(); S.toast('Atendimento concluído e lançado no financeiro.'); done(); }
          catch (er) { sub.disabled = false; S.toast(er.message, true); if (er.data && er.data.code === 'bad_status') { m.close(); done(); } }
        };
        return;
      }
      done();
    } catch (e) { S.toast(e.message, true); if (btn) btn.disabled = false; if (e.status === 409) done(); }
  }

  async function apptDetails(a, done) {
    let hist = [];
    try { hist = (await S.get(`/api/appointments/${a.id}`)).history; } catch (e) { /* mostra sem histórico */ }
    const labels = { created: 'Criado', updated: 'Editado', confirmed: 'Confirmado', completed: 'Concluído', cancelled: 'Cancelado', reopened: 'Reaberto' };
    const m = modal(`<h2>${esc(a.client_name)}</h2>
      <p>${S.badge(a.status)}</p>
      <p class="muted">${esc(a.procedure_name)}${a.kind === 'maintenance' ? ' (manutenção)' : ''} · ${a.duration_min} min<br>
      ${S.date(a.scheduled_date)} às ${a.scheduled_time}<br>Valor combinado: ${S.money(a.price_cents)}
      ${a.status === 'completed' ? `<br>Recebido: <b>${S.money(a.received_cents)}</b> em ${S.date(a.completed_date)}` : ''}
      ${a.cancel_reason ? `<br>Motivo do cancelamento: ${esc(a.cancel_reason)}` : ''}
      <br>Telefone: <a href="https://wa.me/55${a.client_phone}" target="_blank" rel="noopener">${S.phone(a.client_phone)}</a>
      ${a.client_email ? `<br>E-mail: ${esc(a.client_email)}` : ''}${a.notes ? `<br>Obs.: ${esc(a.notes)}` : ''}</p>
      <h3 class="eyebrow" style="margin-top:1rem">Histórico</h3>
      <ul class="timeline">${hist.map(h => `<li>${labels[h.action] || h.action} — ${new Date(h.at).toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' })}</li>`).join('') || '<li>—</li>'}</ul>
      <div class="foot">${a.status === 'pending' || a.status === 'confirmed' ? '<button class="btn" id="ed">Editar</button>' : ''}<button class="btn primary" data-close>Fechar</button></div>`);
    const ed = $('#ed', m.el); if (ed) ed.onclick = () => { m.close(); apptForm(a, done); };
  }

  async function apptForm(a, done) {
    let procs, clients;
    try { [procs, clients] = await Promise.all([S.get('/api/procedures'), S.get('/api/clients')]); }
    catch (e) { return S.toast(e.message, true); }
    const active = procs.items.filter(p => p.active || (a && p.id === a.procedure_id));
    const m = modal(`<h2>${a ? 'Editar agendamento' : 'Novo agendamento'}</h2>
      <form id="af" novalidate autocomplete="off">
        <label class="field"><span>Nome da cliente *</span><input name="client_name" list="cl-list" placeholder="Nome da cliente" maxlength="120" value="${esc(a ? a.client_name : '')}"></label>
        <datalist id="cl-list">${clients.items.map(c => `<option value="${esc(c.name)}">${S.phone(c.phone)}</option>`).join('')}</datalist>
        <label class="field"><span>Telefone / WhatsApp *</span><input name="phone" inputmode="tel" placeholder="(11) 90000-0000" value="${esc(a ? S.phone(a.client_phone) : '')}"></label>
        <label class="field"><span>E-mail da cliente (opcional)</span><input name="email" type="email" placeholder="E-mail da cliente (opcional)" value="${esc(a ? a.client_email || '' : '')}"></label>
        <label class="field"><span>Procedimento *</span><select name="procedure_id"><option value="">Escolha o procedimento</option>
          ${active.map(p => `<option value="${p.id}" ${a && a.procedure_id === p.id ? 'selected' : ''}>${esc(p.name)}${p.active ? '' : ' (inativo)'}</option>`).join('')}</select></label>
        ${active.length ? '' : '<p class="form-error">Nenhum procedimento ativo. Cadastre em “Procedimentos” primeiro.</p>'}
        <label class="field" id="kind-wrap" hidden><span>Tipo de atendimento</span><select name="kind"><option value="procedure">Procedimento</option><option value="maintenance">Manutenção</option></select></label>
        <div class="row2 keep"><label class="field"><span>Data *</span><input type="date" name="date" value="${a ? a.scheduled_date : ''}"></label>
          <label class="field"><span>Horário *</span><input type="time" name="time" value="${a ? a.scheduled_time : ''}"></label></div>
        <label class="field"><span>Valor (R$)</span><div class="money"><input name="price" inputmode="decimal" placeholder="0,00" value="${a ? S.moneyInput(a.price_cents) : ''}"></div>
          <p class="hint" id="price-hint">Preenchido automaticamente pelo procedimento; você pode ajustar.</p></label>
        <label class="field"><span>Observações (opcional)</span><textarea name="notes" maxlength="1000">${esc(a ? a.notes || '' : '')}</textarea></label>
        <div id="warns"></div>
        <div class="foot"><button type="button" class="btn" data-close>Cancelar</button><button class="btn primary" type="submit">Salvar</button></div>
      </form>`);
    const f = $('#af', m.el);
    if (a) f.kind.value = a.kind;
    let clientId = a ? a.client_id : null;
    let priceTouched = !!a;
    const refreshKind = () => {
      const p = procs.items.find(x => x.id === Number(f.procedure_id.value));
      const hasM = p && p.maintenance_price_cents != null;
      $('#kind-wrap', m.el).hidden = !hasM;
      if (!hasM) f.kind.value = 'procedure';
      if (p && !priceTouched) f.price.value = S.moneyInput(f.kind.value === 'maintenance' ? p.maintenance_price_cents : p.price_cents);
    };
    f.procedure_id.onchange = () => { priceTouched = false; refreshKind(); };
    f.kind.onchange = () => { priceTouched = false; refreshKind(); };
    f.price.oninput = () => { priceTouched = true; };
    refreshKind();
    f.client_name.addEventListener('change', () => {
      const match = clients.items.filter(c => c.name.toLowerCase() === f.client_name.value.trim().toLowerCase());
      if (match.length === 1) { clientId = match[0].id; f.phone.value = S.phone(match[0].phone); if (!f.email.value) f.email.value = match[0].email || ''; }
      else clientId = null;
    });
    let force = false;
    f.onsubmit = async e => {
      e.preventDefault(); clearErrors(f); $('#warns', m.el).innerHTML = '';
      const body = { client_id: clientId, client_name: f.client_name.value, phone: f.phone.value, email: f.email.value, procedure_id: f.procedure_id.value,
        kind: f.kind.value, date: f.date.value, time: f.time.value, notes: f.notes.value, force };
      if (!body.client_name.trim()) return fieldError(f, 'client_name', 'Informe o nome da cliente.');
      if (!body.procedure_id) return fieldError(f, 'procedure_id', 'Escolha o procedimento.');
      if (!body.date) return fieldError(f, 'date', 'Informe a data.');
      if (!body.time) return fieldError(f, 'time', 'Informe o horário.');
      if (f.price.value.trim()) { const c = S.parseMoney(f.price.value); if (c === null) return fieldError(f, 'price', 'Valor inválido.'); body.price_cents = c; }
      const sub = $('[type=submit]', f); sub.disabled = true;
      try {
        await (a ? S.put(`/api/appointments/${a.id}`, body) : S.post('/api/appointments', body));
        m.close(); S.toast(a ? 'Agendamento atualizado.' : 'Agendamento salvo.'); done();
      } catch (er) {
        sub.disabled = false;
        if (er.data && er.data.code === 'warning') {
          force = true; sub.textContent = 'Salvar mesmo assim';
          $('#warns', m.el).innerHTML = `<div class="warn-box">${er.data.warnings.map(esc).join('<br>')}</div>`;
        } else if (!(er.data && er.data.field && fieldError(f, er.data.field, er.message))) S.toast(er.message, true);
      }
    };
    ['date', 'time', 'procedure_id', 'kind'].forEach(n => f[n].addEventListener('change', () => { if (force) { force = false; $('[type=submit]', f).textContent = 'Salvar'; $('#warns', m.el).innerHTML = ''; } }));
  }

  // ---------- procedimentos ----------
  let procState = [];
  async function vProcedures(alive) {
    const r = await S.get('/api/procedures');
    if (!alive()) return;
    procState = r.items.map(p => ({ ...p, _new: false, _dirty: false, _file: null, _remove: false }));
    renderProcs();
  }
  function procCard(p, i) {
    const img = p._preview || p.image_url;
    return `<form class="proc ${p.active ? '' : 'inactive'}" data-i="${i}" novalidate>
      <div class="left"><div class="thumb">${img ? `<img src="${esc(img)}" alt="">` : 'RB'}</div>
        <label class="btn" style="cursor:pointer">Trocar imagem<input type="file" name="image" accept="image/*" hidden></label>
        ${img ? '<button type="button" class="btn sm" data-rm-img>Remover imagem</button>' : ''}
        <small>Foto da galeria ou câmera do celular • até 40 MB</small></div>
      <div class="right">
        <label class="field"><span>Nome do procedimento *</span><input name="name" maxlength="100" value="${esc(p.name)}" placeholder="Ex.: Volume Brasileiro"></label>
        <label class="field"><span>Descrição</span><textarea name="description" maxlength="600" placeholder="Descreva o procedimento">${esc(p.description)}</textarea></label>
        <div class="row2 keep"><label class="field"><span>Valor do procedimento (R$) *</span><input name="price" inputmode="decimal" value="${S.moneyInput(p.price_cents)}"></label>
          <label class="field"><span>Valor da manutenção (R$)</span><input name="mprice" inputmode="decimal" value="${S.moneyInput(p.maintenance_price_cents)}"></label></div>
        <div class="row2 keep"><label class="field"><span>Duração procedimento (min) *</span><input name="dur" inputmode="numeric" value="${p.duration_min ?? ''}"></label>
          <label class="field"><span>Duração manutenção (min)</span><input name="mdur" inputmode="numeric" value="${p.maintenance_duration_min ?? ''}"></label></div>
        <div class="proc-actions"><label class="switch"><input type="checkbox" name="active" ${p.active ? 'checked' : ''}> Ativo (aparece na agenda)</label>
          <span>${p._new ? '' : `<small>${p.usage_count} atendimento(s)</small> `}<button type="button" class="btn sm danger" data-del>Excluir</button></span></div>
      </div></form>`;
  }
  function renderProcs() {
    view.innerHTML = `<div class="card">
      <div class="page-head"><div><p class="eyebrow">Procedimentos</p><h1>Gerenciar procedimentos</h1>
        <p>Para aparecer e poder ser escolhido na agenda, o procedimento precisa estar ativo e ter um valor definido.</p></div>
        <div class="actions"><button class="btn" id="add-proc">+ Procedimento</button><button class="btn primary" id="save-procs">Salvar procedimentos</button></div></div>
      <div id="plist">${procState.length ? procState.map(procCard).join('') : '<div class="empty">Nenhum procedimento cadastrado ainda. Clique em “+ Procedimento”.</div>'}</div></div>`;
    $('#add-proc').onclick = () => {
      procState.unshift({ id: null, _new: true, _dirty: true, name: '', description: '', price_cents: null, maintenance_price_cents: null, duration_min: null, maintenance_duration_min: null, active: true, usage_count: 0 });
      syncFromDom(); renderProcs(); $('.proc input[name=name]').focus();
    };
    $('#save-procs').onclick = saveProcs;
    const list = $('#plist');
    list.addEventListener('input', e => { const f = e.target.closest('.proc'); if (f) procState[f.dataset.i]._dirty = true; });
    list.addEventListener('change', e => {
      const f = e.target.closest('.proc'); if (!f) return;
      const p = procState[f.dataset.i]; p._dirty = true;
      if (e.target.name === 'image' && e.target.files[0]) {
        p._file = e.target.files[0]; p._remove = false;
        if (p._file.size > 40 * 1024 * 1024) { S.toast('A imagem passa de 40 MB.', true); p._file = null; return; }
        p._preview = URL.createObjectURL(p._file); syncFromDom(); renderProcs();
      }
      if (e.target.name === 'active') f.classList.toggle('inactive', !e.target.checked);
    });
    list.addEventListener('click', async e => {
      const f = e.target.closest('.proc'); if (!f) return;
      const i = Number(f.dataset.i), p = procState[i];
      if (e.target.closest('[data-rm-img]')) { p._file = null; p._preview = null; p.image_url = null; p._remove = true; p._dirty = true; syncFromDom(); renderProcs(); }
      if (e.target.closest('[data-del]')) {
        if (p._new) { procState.splice(i, 1); syncFromDom(); return renderProcs(); }
        const hasHist = p.usage_count > 0;
        const ok = await confirmBox('Excluir procedimento', hasHist ? `“${esc(p.name)}” possui ${p.usage_count} atendimento(s) no histórico. Ele será removido da lista e da agenda, mas os atendimentos e valores antigos continuarão preservados.` : `Excluir “${esc(p.name)}” definitivamente?`, 'Excluir', true);
        if (!ok) return;
        try { await S.delete(`/api/procedures/${p.id}`); S.toast('Procedimento excluído.'); route(); } catch (er) { S.toast(er.message, true); }
      }
    });
  }
  function syncFromDom() {
    $$('.proc').forEach(f => {
      const p = procState[f.dataset.i]; if (!p) return;
      p.name = f.name.value; p.description = f.description.value;
      p._price = f.price.value; p._mprice = f.mprice.value; p._dur = f.dur.value; p._mdur = f.mdur.value; p.active = f.active.checked;
      p.price_cents = S.parseMoney(f.price.value); p.maintenance_price_cents = S.parseMoney(f.mprice.value);
      p.duration_min = f.dur.value ? Number(f.dur.value) : null; p.maintenance_duration_min = f.mdur.value ? Number(f.mdur.value) : null;
    });
  }
  async function saveProcs() {
    syncFromDom();
    const btn = $('#save-procs');
    const todo = procState.filter(p => p._dirty);
    if (!todo.length) return S.toast('Nenhuma alteração para salvar.');
    // validação prévia, com mensagem no campo
    for (const p of todo) {
      const f = $(`.proc[data-i="${procState.indexOf(p)}"]`); clearErrors(f);
      if (!p.name.trim()) return fieldError(f, 'name', 'Informe o nome.');
      if (p.price_cents === null) return fieldError(f, 'price', 'Informe o valor.');
      if (!(p.duration_min > 0)) return fieldError(f, 'dur', 'Informe a duração em minutos.');
      if ((f.mprice.value.trim() !== '') !== (f.mdur.value.trim() !== '')) return fieldError(f, f.mprice.value.trim() ? 'mdur' : 'mprice', 'Informe valor e duração da manutenção.');
    }
    btn.disabled = true;
    let okN = 0, failed = false;
    for (const p of todo) {
      const fd = new FormData();
      fd.append('name', p.name); fd.append('description', p.description);
      fd.append('price_cents', p.price_cents); fd.append('duration_min', p.duration_min);
      if (p.maintenance_price_cents !== null) { fd.append('maintenance_price_cents', p.maintenance_price_cents); fd.append('maintenance_duration_min', p.maintenance_duration_min); }
      fd.append('active', p.active ? '1' : '0');
      if (p._file) fd.append('image', p._file);
      if (p._remove) fd.append('remove_image', '1');
      try { await (p._new ? S.post('/api/procedures', fd) : S.put(`/api/procedures/${p.id}`, fd)); okN++; p._dirty = false; }
      catch (er) {
        failed = true; S.toast(`“${p.name}”: ${er.message}`, true);
        const f = $(`.proc[data-i="${procState.indexOf(p)}"]`);
        const map = { price_cents: 'price', duration_min: 'dur', maintenance_price_cents: 'mprice', maintenance_duration_min: 'mdur' };
        if (er.data && er.data.field) fieldError(f, map[er.data.field] || er.data.field, er.message);
        break;
      }
    }
    btn.disabled = false;
    if (okN && !failed) { S.toast('Procedimentos salvos.'); return route(); }
    if (okN) S.toast(`${okN} salvo(s) antes do erro.`);
  }

  // ---------- clientes ----------
  async function vClients(alive) {
    view.innerHTML = `<div class="page-head"><div><p class="eyebrow">Relacionamento</p><h1>Clientes</h1><p>Cadastro e histórico de atendimentos.</p></div>
      <div class="actions"><button class="btn primary" id="new-client">+ Nova cliente</button></div></div>
      <div class="toolbar"><input class="grow" type="search" id="cq" placeholder="Buscar por nome, telefone ou e-mail"></div><div class="list" id="clist"></div>`;
    const load = async () => {
      const q = $('#cq').value.trim();
      try {
        const r = await S.get('/api/clients' + (q ? '?q=' + encodeURIComponent(q) : ''));
        if (!alive()) return;
        $('#clist').innerHTML = r.items.length ? r.items.map(c => `<div class="item" data-id="${c.id}"><div class="main"><b>${esc(c.name)}</b>
          <small>${S.phone(c.phone)}${c.email ? ' · ' + esc(c.email) : ''}</small>
          <small>${c.completed_count} atendimento(s) concluído(s) · ${S.money(c.total_received_cents)}${c.last_visit ? ' · último: ' + S.date(c.last_visit) : ''}</small></div>
          <div class="side"><button class="btn sm" data-act="view">Histórico</button><button class="btn sm" data-act="edit">Editar</button></div></div>`).join('')
          : '<div class="empty">Nenhuma cliente encontrada.</div>';
        $('#clist')._items = Object.fromEntries(r.items.map(c => [c.id, c]));
      } catch (e) { $('#clist').innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
    };
    let t; $('#cq').oninput = () => { clearTimeout(t); t = setTimeout(load, 250); };
    $('#new-client').onclick = () => clientForm(null, load);
    $('#clist').addEventListener('click', async e => {
      const b = e.target.closest('[data-act]'); if (!b) return;
      const c = $('#clist')._items[b.closest('.item').dataset.id];
      if (b.dataset.act === 'edit') return clientForm(c, load);
      try {
        const r = await S.get(`/api/clients/${c.id}`);
        modal(`<h2>${esc(c.name)}</h2><p class="muted">${S.phone(c.phone)}${c.email ? '<br>' + esc(c.email) : ''}${c.notes ? '<br>' + esc(c.notes) : ''}</p>
          <div class="list">${r.appointments.map(a => `<div class="item"><div class="main"><b>${esc(a.procedure_name)}${a.kind === 'maintenance' ? ' (manutenção)' : ''}</b>
          <small>${S.date(a.scheduled_date)} às ${a.scheduled_time} · ${S.money(a.status === 'completed' ? a.received_cents : a.price_cents)}</small></div>${S.badge(a.status)}</div>`).join('') || '<div class="empty">Sem atendimentos.</div>'}</div>
          <div class="foot"><button class="btn primary" data-close>Fechar</button></div>`);
      } catch (er) { S.toast(er.message, true); }
    });
    await load();
  }
  function clientForm(c, done) {
    const m = modal(`<h2>${c ? 'Editar cliente' : 'Nova cliente'}</h2><form id="cform" novalidate>
      <label class="field"><span>Nome *</span><input name="name" maxlength="120" value="${esc(c ? c.name : '')}"></label>
      <label class="field"><span>Telefone / WhatsApp *</span><input name="phone" inputmode="tel" value="${esc(c ? S.phone(c.phone) : '')}"></label>
      <label class="field"><span>E-mail (opcional)</span><input name="email" type="email" value="${esc(c ? c.email || '' : '')}"></label>
      <label class="field"><span>Observações</span><textarea name="notes" maxlength="1000">${esc(c ? c.notes || '' : '')}</textarea></label>
      <div class="foot">${c && c.appointments_count === 0 ? '<button type="button" class="btn danger" id="del" style="margin-right:auto">Excluir</button>' : ''}<button type="button" class="btn" data-close>Cancelar</button><button class="btn primary" type="submit">Salvar</button></div></form>`);
    const f = $('#cform', m.el);
    f.onsubmit = async e => {
      e.preventDefault(); clearErrors(f);
      if (!f.name.value.trim()) return fieldError(f, 'name', 'Informe o nome.');
      const sub = $('[type=submit]', f); sub.disabled = true;
      try { await (c ? S.put(`/api/clients/${c.id}`, Object.fromEntries(new FormData(f))) : S.post('/api/clients', Object.fromEntries(new FormData(f)))); m.close(); S.toast('Cliente salva.'); done(); }
      catch (er) { sub.disabled = false; if (!(er.data && er.data.field && fieldError(f, er.data.field, er.message))) S.toast(er.message, true); }
    };
    const del = $('#del', m.el);
    if (del) del.onclick = async () => { try { await S.delete(`/api/clients/${c.id}`); m.close(); S.toast('Cliente excluída.'); done(); } catch (er) { S.toast(er.message, true); } };
  }

  // ---------- financeiro ----------
  let fin = { mode: 'monthly', ref: null, procedure_id: '' };
  async function vFinance(alive) {
    fin.ref = fin.ref || S.todayISO().slice(0, 7);
    const procs = (await S.get('/api/procedures')).items;
    if (!alive()) return;
    view.innerHTML = `<div class="card">
      <p class="eyebrow">Financeiro</p><h1 class="serif" style="font-size:1.9rem;margin-bottom:.3rem">Ganhos do Studio RB</h1>
      <p class="muted" style="margin:0 0 1.2rem">Valores calculados pelos atendimentos marcados como Concluído.</p>
      <div style="display:flex;justify-content:space-between;align-items:flex-end;gap:1rem;flex-wrap:wrap;margin-bottom:1.2rem">
        <div class="tabs" id="fmode"><button class="pill" data-m="monthly">Mensal</button><button class="pill" data-m="quarterly">Trimestral</button><button class="pill" data-m="annual">Anual</button></div>
        <label class="field" style="margin:0"><span>Referência</span><input type="month" id="fref" value="${fin.ref}" min="2020-01" max="2100-12"></label></div>
      <div id="fbody"><div class="loading"><span class="spin"></span></div></div></div>`;
    $$('#fmode .pill').forEach(b => { b.classList.toggle('active', b.dataset.m === fin.mode); b.onclick = () => { fin.mode = b.dataset.m; $$('#fmode .pill').forEach(x => x.classList.toggle('active', x === b)); loadFin(alive, procs); }; });
    $('#fref').onchange = e => { if (e.target.value) { fin.ref = e.target.value; loadFin(alive, procs); } };
    await loadFin(alive, procs);
  }
  async function loadFin(alive, procs) {
    const box = $('#fbody');
    try {
      const p = new URLSearchParams({ mode: fin.mode, ref: fin.ref }); if (fin.procedure_id) p.set('procedure_id', fin.procedure_id);
      const d = await S.get('/api/finance?' + p);
      if (!alive() || !$('#fbody')) return;
      const max = Math.max(...d.chart.map(c => c.total_cents), 1);
      box.innerHTML = `
        <div class="stats five">
          <div class="stat sm"><b>${esc(d.short)}</b><span>Período</span></div>
          <div class="stat sm"><b class="pink">${S.money(d.total_cents)}</b><span>Ganhos</span></div>
          <div class="stat sm"><b>${d.count}</b><span>Atendimentos</span></div>
          <div class="stat sm"><b>${d.clients}</b><span>Clientes</span></div>
          <div class="stat sm"><b>${S.money(d.average_cents)}</b><span>Ticket médio</span></div></div>
        ${d.chart.length > 1 ? `<div class="chart" aria-label="Ganhos por mês">${d.chart.map(c => `<div class="col" title="${esc(c.label)}: ${S.money(c.total_cents)}"><i style="height:${Math.max(2, c.total_cents / max * 100)}%"></i><small>${esc(c.label.split('/')[0])}</small></div>`).join('')}</div>` : ''}
        <p class="eyebrow" style="margin-top:1.6rem">Procedimentos</p><h2 class="serif" style="font-size:1.25rem;margin-bottom:.6rem">Ganhos por serviço</h2>
        ${d.services.length ? d.services.map(s => `<div class="svc"><div><b>${esc(s.name)}</b><br><small>${s.count} atendimento${s.count > 1 ? 's' : ''} · ${String(s.share).replace('.', ',')}% do faturamento</small></div>
          <div class="val">${S.money(s.total_cents)}</div><div class="bar"><i style="width:${s.share}%"></i></div></div>`).join('') : '<div class="empty">Nenhum procedimento concluído neste período.</div>'}
        <p class="eyebrow" style="margin-top:1.8rem">Atendimentos</p><h2 class="serif" style="font-size:1.25rem;margin-bottom:.6rem">Procedimentos concluídos no período</h2>
        <div class="toolbar"><select id="fproc"><option value="">Todos os procedimentos</option>${procs.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('')}</select></div>
        ${d.items.length ? `<div class="table-wrap"><table><thead><tr><th>Cliente</th><th>Procedimento</th><th>Data</th><th>Horário</th><th class="num">Valor recebido</th><th>Status</th></tr></thead><tbody>
          ${d.items.map(i => `<tr><td>${esc(i.client_name)}</td><td>${esc(i.procedure_name)}${i.kind === 'maintenance' ? ' <small>(manut.)</small>' : ''}</td><td>${S.date(i.completed_date)}</td><td>${i.scheduled_time}</td><td class="num">${S.money(i.received_cents)}</td><td>${S.badge(i.status)}</td></tr>`).join('')}</tbody></table></div>`
          : '<div class="empty">Nenhum atendimento concluído neste período.</div>'}`;
      $('#fproc').value = fin.procedure_id;
      $('#fproc').onchange = e => { fin.procedure_id = e.target.value; loadFin(alive, procs); };
    } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  }

  // ---------- configurações ----------
  async function vSettings(alive) {
    const s = await S.get('/api/settings');
    if (!alive()) return;
    view.innerHTML = `<div class="page-head"><div><p class="eyebrow">Studio RB</p><h1>Configurações</h1></div></div>
      <div class="card"><h2 class="serif">Studio</h2><form id="sf" novalidate style="max-width:460px">
        <label class="field"><span>Nome do studio</span><input name="studio_name" maxlength="80" value="${esc(s.studio_name)}"></label>
        <div class="row2 keep"><label class="field"><span>Abre às</span><input type="time" name="opening_time" value="${s.opening_time}"></label>
        <label class="field"><span>Fecha às</span><input type="time" name="closing_time" value="${s.closing_time}"></label></div>
        <p class="hint" style="margin-bottom:1rem">O expediente é usado para avisar quando um horário ficar fora dele.</p>
        <button class="btn primary" type="submit">Salvar</button></form></div>
      <div class="card"><h2 class="serif">Minha conta</h2><form id="af2" novalidate style="max-width:460px">
        <label class="field"><span>Nome</span><input name="name" value="${esc(session.user.name)}"></label>
        <label class="field"><span>E-mail de acesso</span><input type="email" name="email" value="${esc(session.user.email)}"></label>
        <button class="btn primary" type="submit">Salvar dados</button></form></div>
      <div class="card"><h2 class="serif">Alterar senha</h2><form id="pf" novalidate style="max-width:460px">
        <label class="field"><span>Senha atual</span><input type="password" name="current" autocomplete="current-password"></label>
        <label class="field"><span>Nova senha</span><div class="pw-wrap"><input type="password" name="password" autocomplete="new-password"><button type="button" class="pw-toggle" data-toggle-pw aria-label="Mostrar senha">👁</button></div><p class="hint">Mínimo de 8 caracteres, com letras e números.</p></label>
        <button class="btn primary" type="submit">Alterar senha</button></form></div>`;
    const wire = (id, fn, okMsg) => { const f = $(id); f.onsubmit = async e => { e.preventDefault(); clearErrors(f); const b = $('[type=submit]', f); b.disabled = true;
      try { await fn(f); S.toast(okMsg); } catch (er) { if (!(er.data && er.data.field && fieldError(f, er.data.field, er.message))) S.toast(er.message, true); } b.disabled = false; }; };
    wire('#sf', async f => { const r = await S.put('/api/settings', Object.fromEntries(new FormData(f))); session.studio_name = r.studio_name; $('#brand-name').textContent = r.studio_name; }, 'Configurações salvas.');
    wire('#af2', async f => { const r = await S.put('/api/account', Object.fromEntries(new FormData(f))); session.user = r.user; $('#who').textContent = r.user.email; }, 'Dados atualizados.');
    wire('#pf', async f => { await S.post('/api/account/password', Object.fromEntries(new FormData(f))); f.reset(); }, 'Senha alterada.');
  }

  // ---------- início ----------
  (async function init() {
    try { session = await S.get('/api/session'); }
    catch (e) { view.innerHTML = `<div class="card"><div class="empty">${esc(e.message)}</div></div>`; return; }
    S.csrf = session.csrf;
    $('#brand-name').textContent = session.studio_name;
    $('#who').textContent = session.user.email;
    route();
  })();
})();
