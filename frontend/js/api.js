/* ============================================================
 * api.js —— 统一请求封装 + 全部后端接口
 * 前端与后端同源（后端把 frontend 目录挂载为静态目录），
 * 因此这里直接使用相对路径 /api/... 即可。
 * 统一响应体：{code:200, message:"success", data:...}
 * ============================================================ */
(function (global) {
  'use strict';

  var BASE = ''; // 与后端同源

  /** 把对象拼成查询字符串，自动忽略空值 */
  function buildQuery(params) {
    if (!params) return '';
    var parts = [];
    Object.keys(params).forEach(function (key) {
      var value = params[key];
      if (value === undefined || value === null || value === '') return;
      parts.push(encodeURIComponent(key) + '=' + encodeURIComponent(value));
    });
    return parts.length ? '?' + parts.join('&') : '';
  }

  // GitHub Pages 预览只读，业务服务器始终使用真实接口。
  var preview = location.hostname === 'lh-boo.github.io';
  if (preview) {
    var notice = document.createElement('div');
    notice.textContent = '界面预览 · 演示数据 · 未连接数据库和模型';
    notice.style.cssText = 'background:#e0efeb;color:#165e55;padding:9px 14px;margin-bottom:16px;border-radius:6px;font-size:13px';
    document.querySelector('main').prepend(notice);
  }

  function demo(path, options) {
    const url = new URL(path, location.origin), q = url.searchParams, route = url.pathname;
    const categories = ['户外','家居','数码'].map((name,i)=>({id:i+1,name,children:[],status:1}));
    const products = ['折叠露营椅','手冲咖啡壶','无线降噪耳机','轻量双肩包','陶瓷马克杯'].map((name,i)=>{
      const cat = categories[[0,1,2,0,1][i]];
      return {id:i+1, name, image:'../assets/item-'+i+'.svg', sku:'HX-100'+i, category_id:cat.id, category:cat.name,
        price:[239,159,699,329,89][i], stock:[86,12,73,52,16][i], status:1,
        brand:['松野','白屿','听岚','松野','白屿'][i], sales:0};
    });
    const customers = ['林晴','周远','许然','程晓','叶舟','李桐'].map((name,i)=>({
      id:i+1,name,phone:'138****102'+i,email:'demo'+i+'@example.com',level:'normal',level_text:'普通客户',status:1
    }));
    const date = n => {
      const d = new Date(); d.setDate(d.getDate()-n);
      return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
    };
    const orders = Array.from({length:180},(_,i)=>{
      const p=products[(i*3+Math.floor(i/4))%5], c=customers[i%6], quantity=1+(i*7%4);
      p.sales+=quantity;
      return {id:i+1,order_no:'HX'+(20180-i),customer_name:c.name,customer_id:c.id,
        status:i<2?'pending':'completed',status_text:i<2?'待付款':'已完成',
        created_at:date(Math.floor(i/3))+' 10:00:00',total_amount:quantity*p.price,
        items:[{product_name:p.name,price:p.price,quantity,subtotal:quantity*p.price}]};
    });
    const sum = rows=>rows.reduce((n,o)=>n+o.total_amount,0);
    customers.forEach(c=>{
      const rows=orders.filter(o=>o.customer_id===c.id);
      Object.assign(c,{orders:rows,recent_orders:rows.slice(0,5),total_orders:rows.length,total_amount:sum(rows),last_order_time:rows[0].created_at});
    });
    const inventory=products.map(p=>({...p,product_name:p.name,product_id:p.id,current_stock:p.stock,
      safe_stock:25,status:p.stock<=25?'warning':'normal'}));
    if (['/api/ai/chat','/api/ai/agent/chat'].includes(route)) {
      const text=options.body.question;
      const stock=/库存|补货/.test(text), sales=/销售|热销/.test(text);
      const label=stock?'inventory':sales?'analytics':'unknown';
      return {answer:stock?'手冲咖啡壶剩余 12 件，陶瓷马克杯剩余 16 件，均低于安全库存 25 件。':sales?
        '近 7 天销售额为 '+sum(orders.slice(0,21))+' 元，共 21 笔订单。':'演示模式可试问「哪些商品需要补货？」或「近七天销售额是多少？」',
        intent:{label,route:stock||sales?'agent':'clarify'},tool_calls:stock||sales?[{tool:stock?'get_low_stock_products':'get_sales_statistics'}]:[],session_id:'demo'};
    }
    if(options.method && options.method!=='GET') throw new Error('预览仅供浏览，请在本地部署后操作');
    const tables={products,inventory,orders,customers};
    const [, ,key,id]=route.split('/');
    if(Object.hasOwn(tables,key)){
      if(id==='warning') return inventory.filter(p=>p.status==='warning');
      if(id) return tables[key].find(p=>p.id===Number(id));
      const list=tables[key].filter(p=>['category_id','status','level'].every(k=>!q.get(k)||String(p[k])===q.get(k)) &&
        [p.name,p.sku,p.order_no,p.customer_name,p.phone].join(' ').toLowerCase().includes((q.get('keyword')||'').toLowerCase()));
      const page=Number(q.get('page')||1),size=Number(q.get('page_size')||10);
      return {list:list.slice((page-1)*size,page*size),total:list.length,page,page_size:size,pages:Math.ceil(list.length/size)};
    }
    const days=Number(q.get('days')||7);
    const routes={
      '/api/analytics/overview':{sales_amount:sum(orders),order_count:orders.length,product_count:5,category_count:3,
        today_order_count:3,pending_order_count:2,stock_total:239,low_stock_count:2,customer_count:6},
      '/api/analytics/sales/trend':Array.from({length:days},(_,i)=>{
        const d=date(days-i-1); return {date:d.slice(5),amount:sum(orders.filter(o=>o.created_at.startsWith(d)))};
      }),
      '/api/analytics/sales/category':categories.map(c=>({name:c.name,amount:products.filter(p=>p.category===c.name).reduce((n,p)=>n+p.sales*p.price,0)})),
      '/api/analytics/top-products':products.sort((a,b)=>b.sales-a.sales),'/api/analytics/inventory':inventory,
      '/api/categories':categories,'/api/ai/models':{preview:true,models:[{name:'意图分类器'},{name:'Qwen 8B'}]}
    };
    return routes[route] || [];
  }

  /** 核心请求方法：自动 JSON 序列化、统一错误处理 */
  async function request(path, options) {
    options = options || {};
    if (preview) return demo(path, options);
    var opts = {
      method: options.method || 'GET',
      headers: Object.assign({}, options.headers)
    };
    if (options.body !== undefined && options.body !== null) {
      if (typeof FormData !== 'undefined' && options.body instanceof FormData) {
        opts.body = options.body; // 文件上传交给浏览器自动设置 Content-Type
      } else {
        opts.headers['Content-Type'] = 'application/json';
        opts.body = JSON.stringify(options.body);
      }
    }

    var res;
    try {
      res = await fetch(BASE + path, opts);
    } catch (e) {
      throw new Error('网络请求失败，请确认后端服务已在 8000 端口启动');
    }

    if (res.status === 401) {
      location.replace('login.html');
      throw new Error('登录已过期');
    }
    var json;
    try {
      json = await res.json();
    } catch (e) {
      throw new Error('响应解析失败（HTTP ' + res.status + '）');
    }

    if (json.code !== 200) {
      var err = new Error(json.message || '请求失败');
      err.code = json.code;
      throw err;
    }
    return json.data;
  }

  var API = {
    preview: preview, request: request,
    buildQuery: buildQuery,

    /* 系统 */
    health: function () { return request('/api/health'); },

    /* 系统日志 */
    logs: {
      list: function (limit) { return request('/api/logs' + buildQuery({ limit: limit || 100 })); }
    },

    /* 数据分析 */
    analytics: {
      overview: function () { return request('/api/analytics/overview'); },
      trend: function (days) { return request('/api/analytics/sales/trend' + buildQuery({ days: days || 7 })); },
      category: function () { return request('/api/analytics/sales/category'); },
      topProducts: function (limit) { return request('/api/analytics/top-products' + buildQuery({ limit: limit || 5 })); },
      inventory: function () { return request('/api/analytics/inventory'); }
    },

    /* 商品 */
    products: {
      list: function (params) { return request('/api/products' + buildQuery(params)); },
      get: function (id) { return request('/api/products/' + id); },
      create: function (body) { return request('/api/products', { method: 'POST', body: body }); },
      update: function (id, body) { return request('/api/products/' + id, { method: 'PUT', body: body }); },
      remove: function (id) { return request('/api/products/' + id, { method: 'DELETE' }); },
      setStatus: function (id, status) {
        return request('/api/products/' + id + '/status', { method: 'PUT', body: { status: status } });
      }
    },

    /* 分类 */
    categories: {
      list: function (tree) {
        return request('/api/categories' + buildQuery({ tree: tree === undefined ? true : tree }));
      },
      create: function (body) { return request('/api/categories', { method: 'POST', body: body }); },
      update: function (id, body) { return request('/api/categories/' + id, { method: 'PUT', body: body }); },
      remove: function (id) { return request('/api/categories/' + id, { method: 'DELETE' }); }
    },

    /* 库存 */
    inventory: {
      list: function (params) { return request('/api/inventory' + buildQuery(params)); },
      warning: function () { return request('/api/inventory/warning'); },
      stockIn: function (body) { return request('/api/inventory/in', { method: 'POST', body: body }); },
      stockOut: function (body) { return request('/api/inventory/out', { method: 'POST', body: body }); }
    },

    /* 订单 */
    orders: {
      list: function (params) { return request('/api/orders' + buildQuery(params)); },
      get: function (id) { return request('/api/orders/' + id); },
      create: function (body) { return request('/api/orders', { method: 'POST', body: body }); },
      update: function (id, body) { return request('/api/orders/' + id, { method: 'PUT', body: body }); },
      cancel: function (id) { return request('/api/orders/' + id + '/cancel', { method: 'POST' }); }
    },

    /* 客户 */
    customers: {
      list: function (params) { return request('/api/customers' + buildQuery(params)); },
      get: function (id) { return request('/api/customers/' + id); },
      create: function (body) { return request('/api/customers', { method: 'POST', body: body }); },
      update: function (id, body) { return request('/api/customers/' + id, { method: 'PUT', body: body }); },
      remove: function (id) { return request('/api/customers/' + id, { method: 'DELETE' }); }
    },

    /* AI 助手 */
    ai: {
      chat: function (body) { return request('/api/ai/chat', { method: 'POST', body: body }); },
      trace: function (limit) { return request('/api/ai/trace' + buildQuery({ limit: limit || 20 })); },
      history: function (sessionId, limit) {
        return request('/api/ai/history' + buildQuery({ session_id: sessionId || 'default', limit: limit || 20 }));
      }
    },

    /* RAG 知识库 */
    rag: {
      search: function (body) { return request('/api/ai/rag/search', { method: 'POST', body: body }); },
      overview: function () { return request('/api/ai/rag/overview'); },
      upload: function (formData) { return request('/api/ai/rag/upload', { method: 'POST', body: formData }); },
      reindex: function () { return request('/api/ai/rag/reindex', { method: 'POST' }); },
      ask: function (body) { return request('/api/ai/rag/ask', { method: 'POST', body: body }); }
    },

    /* 商品 Agent */
    agent: {
      chat: function (body) { return request('/api/ai/agent/chat', { method: 'POST', body: body }); }
    },

    /* MCP 工具中心 */
    mcp: {
      tools: function () { return request('/api/ai/mcp/tools'); },
      call: function (body) { return request('/api/ai/mcp/call', { method: 'POST', body: body }); }
    }
  };

  global.API = API;
})(window);
