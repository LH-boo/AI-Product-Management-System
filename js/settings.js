(function () {
  const rows = document.getElementById('modelRows');
  const check = document.getElementById('probe');
  const refresh = document.getElementById('reload');
  const config = document.getElementById('configReadout');
  function render(m, index) {
    const status = API.preview ? '未连接 · 演示' : !m.calls ? '暂无调用' : m.success ? '上次调用成功' : '上次调用失败';
    const fields = [['版本',m.version || '未标注'],['调用次数',m.calls],['失败次数',m.errors],
      ['上次耗时',m.ms == null ? '—' : m.ms+' ms'],['最近调用',m.timestamp ? new Date(m.timestamp*1000).toLocaleString() : '—']];
    return '<section class="card"><div class="card-head"><strong>'+(index?'回答生成':'意图识别')+
      '</strong><span class="tag '+(m.calls?(m.success?'tag-success':'tag-danger'):'')+'">'+status+'</span></div>'+
      '<div class="card-body"><h2>'+escapeHtml(m.name)+'</h2><p class="ai-meta">'+escapeHtml(m.mode || '预览模式')+
      '</p><dl>'+fields.map(([k,v])=>'<dt>'+k+'</dt><dd>'+escapeHtml(v ?? '—')+'</dd>').join('')+'</dl></div></section>';
  }
  async function update(probe=false) {
    const target = rows || config;
    if (rows) check.disabled = refresh.disabled = true;
    target.textContent = probe ? '正在检测，请稍候…' : '正在读取配置…';
    try {
      const data=await API.request('/api/ai/models'+(probe?'/check':''),{method:probe?'POST':'GET'});
      if (rows) rows.innerHTML=data.models.map(render).join('');
      else config.textContent=API.preview?'预览环境不读取服务器配置。':
        '分类置信度阈值 '+(data.threshold ?? '不适用')+' · 检索条数 '+data.top_k+' · 分块长度 '+data.chunk_size;
    } catch(e) { target.textContent=e.message; }
    finally { if(rows){check.disabled=API.preview; refresh.disabled=false;} }
  }
  if(rows){check.onclick=()=>update(true); refresh.onclick=()=>update();}
  update();
})();
