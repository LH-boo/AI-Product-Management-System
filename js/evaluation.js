(() => {
  const el = id => document.getElementById(id);
  const report=el('report'), state=el('state'), run=el('run'), download=el('download');
  let result;
  if(API.preview){
    state.textContent='只读预览。请在已连接 Chroma 和 ES 的本地服务中运行评估。';
    run.disabled=true;
  }
  function show(data){
    const cell=v=>'<td><progress max="1" value="'+Number(v)+'"></progress>'+Number(v).toFixed(3)+'</td>';
    const rows=Object.entries(data.summary).map(([name,s])=>
      '<tr><td>'+escapeHtml(name)+'</td>'+cell(s.recall)+cell(s.mrr)+cell(s.ndcg)+'</tr>').join('');
    state.textContent=data.encoder+' · '+data.details.length+' 个问题 · 前 '+data.k+' 份文档';
    report.innerHTML='<div class="table-wrap"><table class="table"><thead><tr><th>策略</th><th>Recall</th><th>MRR</th><th>NDCG</th></tr></thead><tbody>'+
      rows+'</tbody></table></div><h3 class="mt-16">逐题查看</h3>'+data.details.map(item=>
      '<details><summary>'+escapeHtml(item.question)+'</summary>正确来源 · '+escapeHtml(item.sources.join('、'))+
      Object.entries(item.scores).map(([n,v])=>'<div>'+escapeHtml(n)+' · '+escapeHtml(v.documents.join(' → ')||'未命中')+'</div>').join('')+'</details>').join('');
  }
  el('bench').onsubmit=async e=>{
    e.preventDefault();
    if(run.disabled)return;
    run.disabled=download.disabled=true;
    report.replaceChildren();
    try{
      const examples=el('samples').value.split(/\r?\n/).filter(s=>s.trim()).map((line,i)=>{
        const [question,paths,...extra]=line.split('|');
        const sources=(paths||'').split(',').map(s=>s.trim()).filter(Boolean);
        if(!question.trim()||!sources.length||extra.length||sources.length>20)throw Error('请检查第 '+(i+1)+' 行问题和来源路径');
        return {question:question.trim(),sources};
      });
      if(!examples.length||examples.length>30)throw Error('每次需要 1 至 30 个问题。');
      state.textContent='正在检索与重排…';
      result=await API.request('/api/ai/rag/evaluate',{method:'POST',body:{examples,k:Number(el('depth').value)}});
      show(result);
      download.disabled=false;
    }catch(err){state.textContent=err.message;}
    finally{run.disabled=false;}
  };
  download.onclick=()=>{
    const a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{type:'application/json'}));
    a.download='retrieval-evaluation.json';
    a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),1000);
  };
})();
