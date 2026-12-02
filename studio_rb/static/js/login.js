(function () {
  const $ = s => document.querySelector(s);
  const show = (el, msg, ok) => { el.textContent = msg; el.hidden = false; el.classList.toggle('ok', !!ok); };
  const busy = (form, on) => form.querySelectorAll('button[type=submit]').forEach(b => { b.disabled = on; });

  const login = $('#login-form');
  if (login) {
    login.addEventListener('submit', async e => {
      e.preventDefault();
      const err = $('#login-error'); err.hidden = true;
      busy(login, true);
      try {
        await S.post('/api/login', { email: login.email.value, password: login.password.value, remember: login.remember.checked }, { noRedirect: true });
        location.href = '/';
      } catch (ex) { show(err, ex.message); busy(login, false); }
    });
    const forgot = $('#forgot-form');
    $('#forgot-open').onclick = () => { login.hidden = true; forgot.hidden = false; forgot.email.value = login.email.value; forgot.email.focus(); };
    $('#forgot-close').onclick = () => { forgot.hidden = true; login.hidden = false; };
    forgot.addEventListener('submit', async e => {
      e.preventDefault();
      const msg = $('#forgot-msg'); msg.hidden = true;
      busy(forgot, true);
      try { const r = await S.post('/api/password/forgot', { email: forgot.email.value }); show(msg, r.message, true); }
      catch (ex) { show(msg, ex.message); }
      busy(forgot, false);
    });
  }

  const reset = $('#reset-form');
  if (reset) {
    reset.addEventListener('submit', async e => {
      e.preventDefault();
      const err = $('#reset-error'); err.hidden = true;
      if (reset.password.value !== reset.password2.value) return show(err, 'As senhas não conferem.');
      busy(reset, true);
      try {
        const token = new URLSearchParams(location.search).get('token') || '';
        await S.post('/api/password/reset', { token, password: reset.password.value });
        show(err, 'Senha alterada! Redirecionando para o login…', true);
        setTimeout(() => (location.href = '/login'), 1400);
      } catch (ex) { show(err, ex.message); busy(reset, false); }
    });
  }
})();
