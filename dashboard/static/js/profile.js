const skillProfile = (() => {
  const storageKey = 'sdm-survey-favorites-v1';
  const get = id => document.getElementById(id);
  const form = get('profile-form');
  const login = get('account-login');
  const password = get('account-password');
  const message = get('account-message');
  let state = null;
  let guestPins = loadGuestPins();
  let mode = 'login';
  let pending = false;
  let generation = 0;

  function loadGuestPins() {
    try {
      const value = JSON.parse(localStorage.getItem(storageKey) || '[]');
      if (Array.isArray(value)) return value.filter(key => typeof key === 'string');
    } catch {}
    return [];
  }
  function selection() {
    return state?.user ? state.pins : guestPins;
  }
  function render() {
    const user = state?.user;
    get('account-title').textContent = user ? user.login : 'Гостевой профиль';
    get('account-kind').textContent = user ? (user.role === 'developer' ? 'Разработчик проекта' : 'Личный профиль') : 'На этом устройстве';
    get('account-initial').textContent = user ? user.login.slice(0, 1).toUpperCase() : '○';
    get('profile-nav').textContent = user ? 'Мой профиль' : 'Войти';
    get('account-intro').textContent = user
      ? 'Твоя подборка доступна при входе в этот профиль.'
      : 'Войди, чтобы открывать свою подборку с разных устройств.';
    get('notebook-summary').textContent = user ? 'Личная подборка пользователя ' + user.login + '.' : 'Гостевая подборка сохраняется в этом браузере.';
    get('account-open').hidden = Boolean(user) || !form.hidden;
    get('account-logout').hidden = !user;
    get('account-open').disabled = !state || pending;
    get('account-logout').disabled = pending;
    form.querySelector('fieldset').disabled = pending || !state;
    window.dispatchEvent(new Event('skill-profile-change'));
  }
  async function exchange(path, body) {
    const options = {credentials: 'same-origin', cache: 'no-store'};
    if (body !== undefined) {
      options.method = 'POST';
      options.headers = {'Content-Type': 'application/json', 'X-CSRF-Token': state?.csrf || ''};
      options.body = JSON.stringify(body);
    }
    const response = await fetch('/api/profile' + path, options);
    if (!response.headers.get('Content-Type')?.includes('application/json')) throw Error('Сервер профилей временно недоступен.');
    const data = await response.json();
    if (!response.ok) {
      const error = Error(data.error || 'Не удалось выполнить запрос.');
      error.status = response.status;
      throw error;
    }
    return data;
  }
  async function refresh() {
    if (pending) return;
    const current = ++generation;
    try {
      const result = await exchange('');
      if (current !== generation) return;
      state = result;
      if (state.user) form.hidden = true;
      if (get('account-retry').hidden === false) message.textContent = '';
      get('account-retry').hidden = true;
    } catch {
      if (current !== generation) return;
      message.textContent = 'Не удалось загрузить профиль. Проверь соединение.';
      get('account-retry').hidden = false;
    }
    render();
  }
  async function change(path, body) {
    if (pending) throw Error('Дождись окончания запроса.');
    ++generation;
    pending = true;
    render();
    try {
      state = await exchange(path, body);
      if (state.user || path === '/logout') form.hidden = true;
    } catch (err) {
      if (err.status === 401 || err.status === 403) state = await exchange('');
      throw err;
    } finally {
      pending = false;
      render();
    }
  }
  function chooseMode(register) {
    mode = register ? 'register' : 'login';
    get('account-submit').textContent = register ? 'Создать профиль' : 'Войти';
    get('account-switch').textContent = register ? 'У меня уже есть профиль' : 'Создать новый профиль';
    get('account-help').textContent = register ? 'Логин: 3–32 символа латиницей, цифры или _. Пароль: 12–128 символов.' : '';
    login.minLength = register ? 3 : 1;
    password.minLength = register ? 12 : 1;
    password.autocomplete = register ? 'new-password' : 'current-password';
    password.value = '';
    message.textContent = '';
  }
  get('account-open').onclick = () => {
    form.hidden = false;
    chooseMode(false);
    render();
    login.focus();
  };
  get('account-switch').onclick = () => { chooseMode(mode !== 'register'); login.focus(); };
  get('account-cancel').onclick = () => {form.reset(); form.hidden = true; message.textContent = ''; render(); get('account-open').focus();};
  get('account-retry').onclick = refresh;
  form.onsubmit = async event => {
    event.preventDefault();
    message.textContent = '';
    try {
      await change('/' + mode, {login: login.value.trim(), password: password.value});
      form.reset();
      message.textContent = 'Вход выполнен.';
      get('account-logout').focus();
    } catch (error) {message.textContent = error.message;}
  };
  get('account-logout').onclick = async () => {
    try {
      await change('/logout', {});
      message.textContent = 'Ты вышел из профиля.';
      get('account-open').focus();
    } catch (error) {message.textContent = error.message;}
  };
  window.addEventListener('focus', refresh);
  window.addEventListener('storage', event => {
    if (event.key === storageKey || event.key === null) {guestPins = loadGuestPins(); render();}
  });
  refresh();
  return {
    selection,
    available: () => Boolean(state) && !pending,
    async toggle(key) {
      const save = !selection().includes(key);
      if (state?.user) {await change('/pins', {key, saved: save}); return;}
      guestPins = save ? [...guestPins, key] : guestPins.filter(item => item !== key);
      try {localStorage.setItem(storageKey, JSON.stringify(guestPins));}
      catch {notify('Гостевая подборка доступна до закрытия страницы');}
      render();
    }
  };
})();
