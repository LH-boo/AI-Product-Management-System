(() => {
  const byId = id => document.getElementById(id);
  const form = byId('login'), password = byId('password'), eye = byId('eye');
  const submit = byId('submit'), error = byId('error');
  const preview = location.hostname === 'lh-boo.github.io' || location.protocol === 'file:';
  const enter = () => location.replace('dashboard.html');
  if (preview) {
    byId('hint').textContent = '界面预览 · 不接收真实账号和密码';
    byId('username').value = '演示账号';
    password.value = 'preview';
    form.querySelectorAll('input').forEach(input => input.disabled = true);
    eye.disabled = true;
    submit.querySelector('span').textContent = '进入演示工作台';
  } else {
    window.addEventListener('pageshow', () => {
      fetch('/api/auth/me', {cache:'no-store'}).then(res => {
        if (res.ok) enter();
      }).catch(() => {});
    });
  }
  eye.onclick = () => {
    const reveal = password.type === 'password';
    password.type = reveal ? 'text' : 'password';
    eye.setAttribute('aria-label', reveal ? '隐藏密码' : '显示密码');
    eye.setAttribute('aria-pressed', String(reveal));
  };
  byId('help').onclick = () => {
    error.textContent = preview ? '点击下方按钮即可进入只读演示。' : '请联系系统管理员确认账号状态或重置密码。';
  };
  form.oninput = () => error.textContent = '';
  form.onsubmit = async event => {
    event.preventDefault();
    if (preview) return enter();
    const username = byId('username').value.trim();
    if (!username) { error.textContent = '请输入账号'; return; }
    submit.disabled = true;
    submit.querySelector('span').textContent = '验证中…';
    try {
      const res = await fetch('/api/auth/login', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({username, password:password.value, remember:byId('remember').checked})
      });
      const data = await res.json();
      if (!res.ok || data.code !== 200) {
        error.textContent = res.status === 401 || res.status === 429 ? data.message : '登录服务暂不可用，请联系管理员。';
        return;
      }
      password.value = '';
      enter();
    } catch {
      error.textContent = '无法连接登录服务，请稍后重试。';
    } finally {
      submit.disabled = false;
      submit.querySelector('span').textContent = '登录';
    }
  };
})();
