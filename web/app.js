"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
} [c]));
const t = (a, b) => eng ? b : a;
const title = w => eng ? w.title : w.zh.replace(/（暂译）$/, '');
const category = c => eng ? ({
  '真人电影': 'Live-action film',
  '真人剧集': 'Live-action series',
  '动画电影': 'Animated film',
  '动画剧集': 'Animated series'
} [c] || 'All formats') : c;
const method = m => ({
  discovery: t('主题探索', 'Themes'),
  baseline: t('标签匹配', 'Tags'),
  vector: 'TF-IDF',
  diverse: 'TF-IDF + MMR'
} [m]);
const get = async (path, params = {}) => {
  const res = await fetch('/api/' + path + '?' + new URLSearchParams(params));
  if (!res.ok) throw Error(t('数据加载失败，请检查本地服务。', 'Could not load the local catalog.'));
  return res.json();
};

function safeRead(key) {
  try {
    const arr = JSON.parse(localStorage.getItem('atlas-' + key) || '[]');
    return Array.isArray(arr) ? arr.filter(k => /^jw_[a-z]+\d+$/.test(k)).slice(-200) : []
  } catch {
    return []
  }
}

function lab() {
  function table(rows, labels, keys) {
    return `<div class="scroll"><table><thead><tr><th>${t('方法','Method')}</th><th>${t('栏目','Lane')}</th>${labels.map(x=>'<th>'+x+'</th>').join('')}</tr></thead><tbody>${rows.map(r=>`<tr><td>${method(r.mode)}</td><td>${r.lane==='same'?t('同类','Same'):t('跨类','Cross')}</td>${keys.map(k=>'<td>'+r[k]+'</td>').join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  $('#other').innerHTML = `<div class="eyebrow">Screen Atlas / Lab</div><h1>${t('推荐实验记录','Ranking experiments')}</h1>
 <article><h2>${t('不同的片单，更容易发现新片吗？','Does variety help discovery?')}</h2>
 <p>${t('历史盲测中，20 人分别评价三种方法的同类与跨类推荐，共 120 份评价。每份含 5 部作品。相关性和多样性为 1–5 分，发现数为平均每份片单标记的部数。','20 participants rated six lists each. Each list contained five titles. Relevance and variety use a 1–5 scale. Discoveries are the average count per list.')}</p>
 ${table(ui.study,[t('相关性','Relevance'),t('多样性','Variety'),t('发现数','Discoveries')],['relevance','diversity','discovery_count'])}
 <p>${t('跨类重排的多样性得分最高，但发现数只有 0.90。这里只涉及四个起点，当前主题探索和双片推荐未参加这次盲测。','Only four starting titles were studied. The current themes and two-title modes were not rated.')}</p></article>
 <article><h2>${t('当前版本的离线对照','Offline comparison')}</h2><p>${t('每类随机抽 10 个起点，共 40 个。每栏最多 200 个位置，去重数为不同作品总数。ILD 越大，片单中作品的平均特征距离越大。该指标与重排器共用相似度定义。','40 stratified seeds, up to 200 slots per lane. ILD uses the same distance as reranking. It describes feature variety, not viewer satisfaction.')}</p>
 ${table(ui.benchmark,[t('填充数','Slots'),t('去重数','Unique'),'ILD'],['filled','unique','ild'])}</article>`;
}

const dialog = $('#sheet'),
  records = new Map()
let ui, eng = localStorage.getItem('atlas-lang') === 'en',
  user = '',
  marks = {},
  page = 'home',
  req = 0,
  timer, flashTimer
let seed = '',
  second = '',
  mode = 'discovery',
  x = .5,
  omit = [],
  offset = 0,
  shelf = 'want',
  expanded = false
const defaults = () => ({
  category: '',
  genre: '',
  deny: [],
  fear: '',
  min: '',
  from: '',
  to: '',
  sort: '',
  q: '',
  hideSearch: false,
  hide: true
})
let filters = defaults()
const labels = () => ({
  want: t('想看', 'Watchlist'),
  like: t('感兴趣', 'Interested'),
  seen: t('看过', 'Watched'),
  skip: t('不喜欢', 'Dislike')
})
const genres = g => eng ? ({
  scifi: 'Sci-Fi',
  documentation: 'Documentary'
} [g] || g[0].toUpperCase() + g.slice(1)) : ui.genres[g] || g

function guest() {
  const raw = localStorage.getItem('atlas-guest')
  if (raw) return JSON.parse(raw)
  return Object.fromEntries([...safeRead('saved').map(k => [k, ['want']]), ...safeRead('watched').map(k => [k,
    ['seen']
  ])])
}
async function post(path, body = {}) {
  const res = await fetch('/api/' + path, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json'
    },
    body: JSON.stringify(body)
  })
  const result = await res.json()
  if (!res.ok) throw Error(result.error || t('操作未完成', 'Request failed'))
  return result
}

function showError(e) {
  const box = dialog.open ? $('#message') : $('#error');
  (box || $('#error')).textContent = e.message
}

function toast(msg) {
  $('#toast').textContent = msg;
  $('#toast').hidden = false;
  clearTimeout(flashTimer)
  flashTimer = setTimeout(() => $('#toast').hidden = true, 1800)
}

function options(items, selected) {
  return Object.entries(items).map(([key, label]) =>
    `<option value="${esc(key)}" ${String(selected)===key?'selected':''}>${esc(label)}</option>`).join('')
}

function select(name, label, items, value = filters[name]) {
  return `<label>${label}<select data-filter="${name}">${options(items,value)}</select></label>`
}
const btn = (a, k, txt, on = false) =>
  `<button data-${a}="${esc(k)}" aria-pressed="${on}">${esc(txt)}</button>`

function layout() {
  document.documentElement.lang = eng ? 'en' : 'zh-CN'
  $('#lang').textContent = t('EN', '中文')
  $('#account').textContent = user || t('登录 / 注册', 'Sign in')
  $('#tabs').innerHTML = Object.entries({
    home: t('发现', 'Discover'),
    list: t('我的片单', 'Library'),
    lab: t('实验室', 'Lab')
  }).map(([k, v]) => btn('page', k, v, page === k)).join('')
  $('#discover').hidden = page === 'lab'
  $('#other').hidden = page !== 'lab'
  $('#foot').textContent = t('Screen Atlas   /   评分优先采用 IMDb，缺失时使用 TMDB 或豆瓣。详情中标注来源。',
    'Screen Atlas   /   IMDb scores where available, otherwise TMDB or Douban. Sources in details.')
  clearTimeout(timer);
  if (page === 'lab') {
    req++;
    lab();
    return
  }
  const names = labels()
  $('#featured').innerHTML = page === 'list' ?
    `<h1>${t('我的片单','My library')}</h1><div class="pills">${Object.entries(names).map(([k,v])=>btn('shelf',k,v+'  '+Object.values(marks).filter(a=>a.includes(k)).length,k===shelf)).join('')}</div>` :
    `<div class="intro"><div><h1>${seed?t('相似作品','Similar titles'):t('探索片库','Explore the catalog')}</h1><span>${ui.count.toLocaleString()} ${t('部作品','titles')}</span></div>
 <label class="search"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg>
 <input id="query" type="search" maxlength="100" placeholder="${seed?t('搜索另一部作品进行双片推荐','Find a second title'):t('搜索片名、别名或系列','Search titles, aliases or collections')}" value="${esc(filters.q)}"></label></div>
 ${seed?`<div class="pills seeds">${[seed,second].filter(Boolean).map(k=>btn('unseed',k,title(records.get(k))+'  ×',true)).join('')} ${select('mode',t('方法','Method'),Object.fromEntries(['discovery','baseline','vector','diverse'].map(k=>[k,method(k)])),mode)}<label>${t('探索度','Explore')} <input type="range" min="0" max="1" step=".1" value="${x}" data-filter="x"></label><button data-shuffle>${t('换一批','Refresh')}</button></div>`:''}`
  $('#controls').innerHTML =
    `<div class="pills formats">${['',...ui.formats].map(k=>btn('cat',k,k?category(k)+'  '+ui.counts[k].toLocaleString():t('全部','All'),filters.category===k)).join('')}</div>`
  tuning()
  refresh()
}

function tuning() {
  let gs = Object.fromEntries(Object.keys(ui.genres).map(k => [k, genres(k)]))
  let fear = {
    '': t('不限', 'Any'),
    avoid: t('排除恐怖片', 'Exclude horror'),
    light: t('至多轻微氛围', 'Atmosphere at most'),
    none: t('完全避开', 'No cues'),
    atmo: t('仅恐怖氛围', 'Atmosphere only'),
    mild: t('仅微恐', 'Mild only'),
    full: t('仅典型恐怖片', 'Full horror only')
  }
  const active = filters.deny.length + Number(!!filters.from) + Number(!!filters.to)
  $('#tuning').innerHTML =
    `<div class="bar">
 ${select('genre',t('题材','Genre'),{'':t('全部题材','All genres'),...gs})}
 ${select('fear',t('恐怖程度','Horror'),fear)}
 ${select('min',t('评分','Rating'),{'':t('不限','Any'),r6:'6.0 +',r7:'7.0 +',r8:'8.0 +',r9:'9.0 +'})}
 ${seed&& !filters.q?'':select('sort',t('排序','Sort'),{'':t('智能推荐','For you'),popular:t('热度','Popular'),year:t('最新上映','Latest'),rating:t('评分最高','Top rated')})}
 <button class="more" data-expand aria-expanded="${expanded}">${t('更多筛选','Filters')}${active?' ('+active+')':''} ${expanded?'−':'＋'}</button>
 <button class="clear" data-reset>${t('重置','Reset')}</button></div>
 ${expanded?`<div class="drawer"><div class="bar"><b>${t('上映年份','Years')}</b>${['from','to'].map(k=>`<input type="number" min="1900" max="2099" data-filter="${k}" placeholder="${k==='from'?1900:new Date().getFullYear()}" aria-label="${k}" value="${esc(filters[k])}">`).join(' – ')}
 ${page==='home'?`<label><input type="checkbox" data-filter="${filters.q?'hideSearch':'hide'}" ${(filters.q?filters.hideSearch:filters.hide)?'checked':''}> ${t('隐藏看过和不喜欢的作品','Hide watched and disliked')}</label>`:''}</div>
 <b>${t('排除题材 · 可多选','Exclude genres')}</b><div class="pills deny">${Object.entries(gs).map(([k,v])=>btn('deny',k,v,filters.deny.includes(k))).join('')}</div>
 <small>${t('恐怖程度根据题材和剧情关键词估计，可能漏标。“完全避开”只保留未识别到恐怖元素的作品。','Intensity is estimated from genres and descriptions. Some scenes may be missed.')}</small></div>`:''}`
}
const plot = w => (!eng && w.description_zh) || w.description || w.description_zh

function image(w) {
  return `<img loading="lazy" referrerpolicy="no-referrer" src="${esc(w.poster?'/poster/'+w.work_id:w.cover)}" alt="${esc(title(w))}">`
}
document.addEventListener('error', e => {
  const img = e.target;
  if (img.tagName !== 'IMG') return
  const w = records.get(img.closest('[data-id]')?.dataset.id)
  if (w?.cover?.includes('image.tmdb.org') && !img.dataset.retry) {
    img.dataset.retry = '1';
    img.src = w.cover.replace('/w342/', '/w500/');
    return
  }
  img.hidden = true;
  img.parentElement.classList.add('missing')
}, true)

function card(w) {
  const id = w.work_id;
  records.set(id, w)
  const flags = marks[id] || []
  const grouped = w.size > 1
  return `<article class="card" data-id="${id}">
 <div class="poster"><button class="open" data-open="${id}"><span class="fallback">${esc(title(w))}</span>${image(w)}
 <span class="summary"><strong>${esc(title(w))}</strong><span>${esc(plot(w))}</span><em>${t('查看详情','Details')} →</em></span></button>
 ${w.rating?`<span class="score">★ ${w.rating.toFixed(1)}</span>`:''}
 <button class="save" data-mark="want" aria-label="${t('想看','Watchlist')}" aria-pressed="${flags.includes('want')}">${flags.includes('want')?'✓':'＋'}</button>
 ${grouped?`<button class="group" data-group="${id}">▤ ${t('系列','Series')} · ${w.size}</button>`:''}</div>
 <button class="name" data-open="${id}" title="${esc(title(w))}">${esc(title(w))}</button>
 <small>${w.year} · ${category(w.category)}${w.genres.filter(g=>g!=='animation').slice(0,1).map(g=>' · '+genres(g)).join('')}</small>
 ${flags.length?`<div class="flags">${flags.map(k=>labels()[k]).join(' · ')}</div>`:''}</article>`
}
const grid = ws => `<div class="grid">${ws.map(card).join('')}</div>`

function params() {
  return {
    ...filters,
    marks,
    offset,
    fear: ({
      none: '0',
      atmo: '1',
      mild: '2',
      full: '3'
    })[filters.fear] || filters.fear,
    min: filters.min.slice(1),
    hide: page === 'home' && (filters.q ? filters.hideSearch : filters.hide),
    shelf: page === 'list' ? shelf : '',
    seed: filters.q ? '' : seed,
    second,
    mode,
    x,
    omit
  }
}
async function refresh() {
  let serial = ++req
  $('#error').textContent = ''
  $('#lanes').setAttribute('aria-busy', 'true')
  try {
    const p = params(),
      data = await post('browse', p)
    if (serial !== req) return
    const empty =
      `<div class="empty">${page==='list'&&!Object.keys(marks).length?t('打开一部作品，标记想看、感兴趣或看过。','Open a title to start a list.'):t('没有匹配的作品，试试减少筛选条件或换用原名。','No matches. Try the original title or fewer filters.')} <button data-reset>${t('重置筛选','Clear filters')}</button></div>`
    $('#pager').innerHTML = ''
    if (data.lanes) {
      $('#notice').textContent = t('点击海报查看推荐依据。', 'Open a title to see shared features.')
      $('#lanes').innerHTML = Object.entries(data.lanes).map(([k, l]) =>
        `<h2>${k==='same'?t('同类佳作','Same format'):t('跨类发现','Across formats')}</h2>${l.items.length?grid(l.items.map(i=>({...i.work,cues:i.cues}))):empty}`
        ).join('')
    } else {
      if (!data.items.length && offset > 0) {
        offset = 0;
        return refresh()
      }
      const msg = seed && filters.q ? t('打开作品后选择「加入双片推荐」', 'Open a title to add it as a second seed') :
        filters.q ? t('搜索结果', 'Search results') : page === 'list' ? labels()[shelf] : filters.sort ? t('片库',
          'Catalog') : Object.keys(marks).length ? t('根据你的片单推荐', 'Based on your library') : t('今日精选',
          'Daily picks')
      $('#notice').innerHTML =
        `<b>${msg}</b><span>${data.matches.toLocaleString()} ${t('部作品','titles')}${data.matches>data.total?t(' · 同系列已折叠',' · Series grouped'):''}</span>`
      $('#lanes').innerHTML = data.items.length ? grid(data.items) : empty
      if (data.total > 24) $('#pager').innerHTML =
        `<button data-step="-24" ${offset?'':'disabled'}>← ${t('上一页','Previous')}</button> ${1+offset/24} / ${Math.ceil(data.total/24)} <button data-step="24" ${offset+24<data.total?'':'disabled'}>${t('下一页','Next')} →</button>`
    }
  } catch (e) {
    if (req === serial) showError(e)
  } finally {
    if (req === serial) $('#lanes').setAttribute('aria-busy', 'false')
  }
}

function sheet(content) {
  $('#panel').innerHTML =
    `<button class="close" data-close aria-label="${t('关闭','Close')}">×</button>${content}<div id="message" role="alert"></div>`
  if (!dialog.open) dialog.showModal()
  dialog.scrollTop = 0
}

function detail(id) {
  const w = records.get(id)
  const score = w.imdb_score ? 'IMDb' : w.tmdb_score ? 'TMDB' : t('豆瓣', 'Douban')
  const other = eng ? w.zh : w.title
  sheet(
    `<div class="detail" data-id="${id}"><div class="still">${image(w)}</div><div>
 <small>${w.year}　${category(w.category)}　${w.rating?score+' ★ '+w.rating.toFixed(1):''}</small>
 <h2>${esc(title(w))}</h2>${other!==title(w)?`<small>${esc(other)}</small>`:''}
 <p class="meta">${w.genres.map(genres).join(' / ')}</p>
 <p>${esc(plot(w))}</p>
 ${(w.cues||[]).map((c,i)=>{const clues=[...c.tags.map(k=>eng?ui.themes[k]||k:k),...c.genres.map(genres),...c.words];return clues.length?`<small>${esc(title(records.get(i?second:seed)))} · ${esc(clues.join(' / '))}</small>`:''}).join('<br>')}
 <div class="pills">${Object.entries(labels()).map(([k,v])=>btn('mark',k,v,(marks[id]||[]).includes(k))).join('')}</div>
 <div class="actions"><button class="primary" data-similar="${id}">${t('找相似','Find similar')}</button>
 ${seed&&id!==seed?`<button data-second="${id}">${t('加入双片推荐','Pair titles')}</button>`:''}
 ${w.series&&w.size!==1?`<button data-group="${id}">${t('查看系列','Collection')} →</button>`:''}</div></div></div>`
    )
}
async function collection(id) {
  const w = records.get(id)
  const data = await post('browse', {
    ...params(),
    seed: '',
    group: w.series,
    sort: '',
    offset: 0,
    q: ''
  })
  sheet(
    `<small>${t('系列作品 · 按上映年份排列','Collection · Release order')}</small><h2>${esc(w.series)} · ${data.total}</h2>${grid(data.items)}`
    )
}

function account(register = false) {
  if (user) return sheet(
    `<h2>${esc(user)}</h2><p>${t('片单保存在这台电脑上，退出后可重新登录。','Your library is stored on this computer.')}</p><button data-logout>${t('退出登录','Sign out')}</button>`
    )
  const action = register ? t('注册', 'Register') : t('登录', 'Sign in')
  sheet(
    `<h2>${action}</h2><form id="auth" data-action="${register?'register':'login'}">
 <input aria-label="username" name="name" required minlength="2" maxlength="24" autocomplete="username" placeholder="${t('用户名','Username')}">
 <input aria-label="password" name="password" type="password" minlength="8" maxlength="128" required autocomplete="${register?'new-password':'current-password'}" placeholder="${t('密码，至少 8 位','Password, 8+ characters')}">
 <button class="primary">${action}</button></form>
 <button data-auth="${register?'login':'register'}">${register?t('已有账号？登录','Sign in'):t('注册本地账号','Create local account')}</button>
 <p>${t('账号仅在本机服务有效，访客片单单独保存。请使用独立密码。','Local accounts only. Guest lists stay separate. Use a unique password.')}</p>`
    )
}

function resetPage(next) {
  page = next;
  filters = defaults();
  offset = 0;
  seed = second = '';
  omit = [];
  expanded = false
}

function session(result) {
  user = result.name;
  marks = user ? result.marks : guest();
  dialog.close();
  resetPage('home');
  layout()
}
document.addEventListener('submit', async e => {
  e.preventDefault()
  try {
    session(await post(e.target.dataset.action, Object.fromEntries(new FormData(e.target))))
  } catch (err) {
    showError(err)
  }
})
let saving = false
async function mark(id, k) {
  if (saving) return
  saving = true
  try {
    const f = new Set(marks[id] || [])
    if (f.has(k)) f.delete(k)
    else {
      if (k === 'skip') {
        f.delete('want');
        f.delete('like')
      } else if (k !== 'seen') f.delete('skip')
      if (k === 'seen') f.delete('want')
      if (k === 'want') f.delete('seen')
      f.add(k)
    }
    if (user) marks = (await post('mark', {
      name: user,
      key: id,
      flags: [...f]
    })).marks
    else {
      if (f.size) marks[id] = [...f];
      else delete marks[id]
      localStorage.setItem('atlas-guest', JSON.stringify(marks))
    }
    if (dialog.open) {
      if ($('.detail')) detail(id)
      else document.querySelectorAll('#panel .card').forEach(c => {
        if (c.dataset.id === id) c.outerHTML = card(records.get(id))
      })
    } else toast((f.has(k) ? t('已标记', 'Added') : t('已取消', 'Removed')) + ' · ' + labels()[k])
    if (page === 'list') layout();
    else refresh()
  } finally {
    saving = false
  }
}

function update() {
  offset = 0;
  omit = [];
  layout()
}
document.addEventListener('click', async e => {
  if (e.target === dialog) {
    dialog.close();
    return
  }
  const b = e.target.closest('button');
  if (!b) return
  const d = b.dataset
  try {
    if ('close' in d) return dialog.close()
    if (b.id === 'account') return account()
    if ('auth' in d) return account(d.auth === 'register')
    if ('logout' in d) return session(await post('logout'))
    if (b.id === 'lang') {
      eng = !eng;
      localStorage.setItem('atlas-lang', eng ? 'en' : 'zh');
      layout();
      return
    }
    if (d.page) {
      resetPage(d.page);
      layout();
      return
    }
    if (d.open) return detail(d.open)
    if (d.group) return await collection(d.group)
    if (d.mark) return await mark(b.closest('[data-id]').dataset.id, d.mark)
    if (d.similar || d.second) {
      dialog.close()
      if (d.similar) {
        seed = d.similar;
        second = ''
      } else second = d.second
      page = 'home';
      filters.q = '';
      filters.category = '';
      filters.sort = '';
      update();
      window.scrollTo(0, 0);
      return
    }
    if (d.unseed) {
      if (d.unseed === seed) seed = second;
      second = '';
      filters.q = '';
      return update()
    }
    if ('cat' in d) {
      filters.category = d.cat;
      return update()
    }
    if ('shelf' in d) {
      shelf = d.shelf;
      return update()
    }
    if ('reset' in d) {
      filters = defaults();
      expanded = false;
      return update()
    }
    if ('expand' in d) {
      expanded = !expanded;
      tuning();
      return
    }
    if (d.deny) {
      let set = new Set(filters.deny);
      if (set.has(d.deny)) set.delete(d.deny);
      else set.add(d.deny);
      filters.deny = [...set];
      return update()
    }
    if ('shuffle' in d) {
      omit.push(...Array.from(document.querySelectorAll('#lanes .card'), el => el.dataset.id))
      if (!$('#lanes .card')) omit = []
      return refresh()
    }
    if (d.step) {
      offset += Number(d.step);
      refresh();
      window.scrollTo(0, 0)
    }
  } catch (err) {
    showError(err)
  }
})
document.addEventListener('change', e => {
  const el = e.target,
    k = el.dataset.filter
  if (!k) return
  if (k === 'x') x = Number(el.value)
  else if (k === 'mode') mode = el.value
  else filters[k] = el.type === 'checkbox' ? el.checked : el.value
  offset = 0;
  omit = [];
  refresh()
})
document.addEventListener('input', e => {
  if (e.target.id !== 'query') return
  filters.q = e.target.value.trim();
  offset = 0;
  omit = [];
  clearTimeout(timer);
  req++;
  timer = setTimeout(() => {
    if (page === 'home') {
      if (seed || expanded) tuning();
      refresh()
    }
  }, 200)
})
async function init() {
  const [info, me] = await Promise.all([get('info'), post('me')])
  ui = info;
  session(me)
}
init().catch(showError)
