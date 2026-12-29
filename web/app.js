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
const title = w => eng ? w.title : (w.zh || w.title).replace(/（暂译）$/, '');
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
  if (!res.ok) throw Error(t('数据加载失败，请检查网络连接。', 'Could not load the catalog.'));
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
  $('#labReport').innerHTML = `<div class="eyebrow">Screen Atlas / Lab</div><h1>${t('推荐实验记录','Ranking experiments')}</h1>
 <article><h2>${t('不同的片单，更容易发现新片吗？','Does variety help discovery?')}</h2>
 <p>${t('历史盲测中，20 人分别评价三种方法的同类与跨类推荐，共 120 份评价。每份含 5 部作品。相关性和多样性为 1–5 分，发现数为平均每份片单标记的部数。','20 participants rated six lists each. Each list contained five titles. Relevance and variety use a 1–5 scale. Discoveries are the average count per list.')}</p>
 ${table(ui.study,[t('相关性','Relevance'),t('多样性','Variety'),t('发现数','Discoveries')],['relevance','diversity','discovery_count'])}
 <p>${t('跨类重排的多样性得分最高，但发现数只有 0.90。这里只涉及四个起点，当前主题探索和双片推荐未参加这次盲测。','Only four starting titles were studied. The current themes and two-title modes were not rated.')}</p></article>
 <article><h2>${t('当前版本的离线对照','Offline comparison')}</h2><p>${t('每类随机抽 10 个起点，共 40 个。每栏最多 200 个位置，去重数为不同作品总数。ILD 越大，片单中作品的平均特征距离越大。该指标与重排器共用相似度定义。','40 stratified seeds, up to 200 slots per lane. ILD uses the same distance as reranking. It describes feature variety, not viewer satisfaction.')}</p>
 ${table(ui.benchmark,[t('填充数','Slots'),t('去重数','Unique'),'ILD'],['filled','unique','ild'])}</article>`;
}

const dialog = $('#sheet'),
  records = new Map()
function readStorage(key) {
  try { return localStorage.getItem(key) } catch { return null }
}
function storePreference(key, value) {
  try { localStorage.setItem(key, value) }
  catch { toast(t('浏览器阻止保存，本次更改仅在当前页面有效。', 'Storage blocked. Changes are temporary.')) }
}
let ui, eng = readStorage('atlas-lang') === 'en',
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
  localArt: false,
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
  try {
    const raw = JSON.parse(readStorage('atlas-guest'))
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
      return Object.fromEntries(Object.entries(raw)
        .filter(([id, flags]) => /^jw_[a-z]+\d+$/.test(id) && Array.isArray(flags))
        .map(([id, flags]) => [id, flags.filter(k => Object.hasOwn(labels(), k))])
        .filter(([, flags]) => flags.length))
    }
  } catch { /* Fall back to the earlier watchlist format. */ }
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
  if (!res.ok) throw Error(localMessage(result.error))
  return result
}

function localMessage(msg) {
  if (!eng) return msg || '操作未完成，请重试。'
  const messages = {
    '登录信息有误，请检查后重试。': 'Check your username and password and try again.',
    '验证码无效或已过期，请重新获取。': 'Invalid or expired code. Request another one.',
    '请输入有效的邮箱地址。': 'Enter a valid email address.',
    '请求过于频繁，请稍后重试。': 'Too many requests. Please try again later.',
    '用户名需 2–24 个字符，密码需 8–128 个字符。': 'Use 2–24 characters for your username and 8–128 for your password.',
    '用户名或邮箱不可用，请更换或登录。': 'Username or email unavailable. Sign in or try another.',
    '邮件发送失败，请稍后重试。': 'Could not send email. Please try later.',
    '该邮箱不可用。': 'Email unavailable.',
    '请先登录。': 'Sign in first.',
    '请重新登录。': 'Please sign in again.',
    '请刷新页面后重新登录。': 'Reload the page and sign in again.',
    '没有找到这份片单。': 'List not found.',
    '作品不存在。': 'Title not found.',
    '单份片单最多可收藏 200 部作品。': 'Each list holds up to 200 titles.',
    '每个账号最多可创建 50 份片单。': 'You can create up to 50 lists.',
    '已有同名片单。': 'A list with this name already exists.',
    '仅管理员可访问。': 'Administrator access required.',
    '评论已不存在。': 'Review no longer available.',
    '不能删除这条评论。': 'You cannot delete this review.',
    '请填写文本。': 'Enter some text.'
  }
  return messages[msg] || 'Request failed. Check your input and try again.'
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


let movieId = '',
  anchor = '',
  spread = .35,
  topicOpen = false,
  administrator = false,
  dailyIndex = 0,
  picks = [],
  relatedRequest = 0,
  nearbyTimer, lastVisited = ''

// Only the work id is public. Shelf contents and search history stay out of shared URLs.
const currentPath = () => page === 'detail' ? '/title/' + movieId : page === 'home' ? '/' : '/#/' + page

function remember() {
  history.replaceState({
    page,
    movieId,
    anchor,
    spread,
    filters,
    seed,
    second,
    mode,
    x,
    omit,
    offset,
    shelf,
    expanded,
    topicOpen,
    dailyIndex,
    y: scrollY,
    depth: history.state?.depth || 0
  }, '', currentPath())
}

function pushRoute() {
  history.pushState({
    depth: (history.state?.depth || 0) + 1
  }, '', currentPath())
  remember()
  window.scrollTo(0, 0)
  dialog.close()
  layout()
}

function navigate(next, preset = {}) {
  remember()
  resetPage(next)
  Object.assign(filters, preset)
  pushRoute()
}

function detail(id) {
  if (!/^jw_[a-z]+\d+$/.test(id)) return
  if (page === 'detail' && movieId === id) {
    dialog.close();
    window.scrollTo(0, 0);
    return
  }
  remember()
  page = 'detail';
  movieId = id;
  anchor = '';
  spread = .35
  pushRoute()
}

function restore(s) {
  dialog.close()
  if (s?.page) {
    ;
    ({
      page,
      movieId,
      anchor,
      spread,
      filters,
      seed,
      second,
      mode,
      x,
      omit,
      offset,
      shelf,
      expanded,
      topicOpen,
      dailyIndex
    } = s)
  } else {
    const match = location.pathname.match(/^\/title\/(jw_[a-z]+\d+)$/)
    resetPage(match ? 'detail' : ({
      '#/list': 'list',
      '#/catalog': 'catalog',
      '#/admin': 'admin'
    } [location.hash] || 'home'))
    movieId = match?.[1] || ''
  }
  if (page === 'admin' && !administrator) resetPage('home')
  layout(s?.y || 0)
}
history.scrollRestoration = 'manual'
window.addEventListener('popstate', e => {
  if (ui) restore(e.state)
})

function layout(scrollPosition) {
  const canonical = $('link[rel="canonical"]')
  if (canonical) canonical.href = location.origin + (page === 'detail' ? '/title/' + movieId : '/')
  const desc = $('meta[name="description"]')
  if (desc) desc.content = t('探索电影与剧集。创建片单，按故事主题发现下一部作品。',
    'Find films and series, build lists and explore related stories.')
  const lanes = $('#lanes')
  if (lanes.dataset.page !== page) {
    lanes.replaceChildren()
    lanes.dataset.page = page
    $('#notice').replaceChildren()
    $('#pager').replaceChildren()
  }
  if (!administrator && page === 'admin') resetPage('home')
  document.documentElement.lang = eng ? 'en' : 'zh-CN'
  document.title = 'Screen Atlas · ' + t('影视探索', 'Discover')
  $('#tabs').setAttribute('aria-label', t('主导航', 'Main navigation'))
  $('#query').setAttribute('aria-label', t('搜索片名、别名或系列', 'Search titles or collections'))
  $('#lang').textContent = t('EN', '中文')
  $('#account').textContent = user || t('登录 / 注册', 'Sign in')
  $('#tabs').innerHTML = Object.entries({
    home: t('发现', 'Discover'),
    catalog: t('片库', 'Catalog'),
    list: t('我的片单', 'Library')
  }).map(([k, v]) => btn('page', k, v, page === k)).join('')
  $('#query').placeholder = seed && page === 'catalog' ? t('搜索另一部作品进行双片推荐', 'Find a second title') : t(
    '搜索片名、别名或系列', 'Search titles or collections')
  $('#query').value = page === 'catalog' ? filters.q : ''
  $('#discover').hidden = page === 'admin' || page === 'detail'
  $('#other').hidden = page !== 'admin'
  $('#movie').hidden = page !== 'detail'
  $('#libraryTop').hidden = page !== 'list'
  $('#foot').textContent = t('Screen Atlas   /   评分优先采用 IMDb，缺失时使用 TMDB 或豆瓣。详情中标注来源。',
    'Screen Atlas   /   IMDb scores where available, otherwise TMDB or Douban. Sources in details.')
  $('#error').textContent = ''
  clearTimeout(timer);
  clearTimeout(nearbyTimer)
  req++;
  relatedRequest++
  if (page !== 'detail') {
    $('#movie').replaceChildren();
    lastVisited = ''
  }
  if ($('#discover').hidden) {
    $('#lanes').replaceChildren();
    $('#featured').replaceChildren()
  }
  if (page !== 'list') $('#libraryTop').replaceChildren()
  if (page !== 'admin') $('#other').replaceChildren()
  if (page === 'admin') return Promise.resolve(socialAdmin()).catch(showError)
  if (page === 'detail') return renderMovie(movieId, scrollPosition)
  const names = labels()
  if (page === 'list') {
    $('#featured').innerHTML =
      `<h1>${t('我的片单','My library')}</h1><div class="pills">${Object.entries(names).map(([k,v])=>btn('shelf',k,v+'  '+Object.values(marks).filter(a=>a.includes(k)).length,k===shelf)).join('')}</div>`
    Promise.resolve(socialLibrary()).catch(showError)
  } else if (page === 'home') {
    const date = new Intl.DateTimeFormat(eng ? 'en-US' : 'zh-CN', {
      month: 'short',
      day: 'numeric',
      weekday: 'short',
      timeZone: 'Asia/Shanghai'
    }).format(new Date())
    $('#featured').innerHTML =
      `<div class="intro"><div><h1>${t('每日推荐','Daily picks')}</h1><span>${date}</span></div><div><button data-topics aria-expanded="${topicOpen}">${t('筛选','Filters')} ${topicOpen?'−':'＋'}</button><button class="link" data-page="catalog">${t('全部','Explore')} ${ui.count.toLocaleString()} ${t('部','titles')} →</button></div></div>`
  } else {
    $('#featured').innerHTML =
      `<div class="intro"><div><h1>${seed?t('相似作品','Similar titles'):t('全部作品','All titles')}</h1><span>${ui.count.toLocaleString()} ${t('部作品','titles')}</span></div></div>` +
      `${seed?`<div class="pills seeds">${[seed,second].filter(Boolean).map(k=>btn('unseed',k,(records.has(k)?title(records.get(k)):k)+'  ×',true)).join('')} ${select('mode',t('方法','Method'),Object.fromEntries(['discovery','baseline','vector','diverse'].map(k=>[k,method(k)])),mode)}<label>${t('探索度','Explore')} <input type="range" min="0" max="1" step=".1" value="${x}" data-filter="x"></label><button data-shuffle>${t('换一批','Refresh')}</button></div>`:''}`
  }
  $('#facets').hidden = page === 'home' && !topicOpen
  $('#controls').innerHTML =
    `<div class="pills formats">${['',...ui.formats].map(k=>btn('cat',k,k?category(k)+(page==='list'?'':'  '+ui.counts[k].toLocaleString()):t('全部','All'),filters.category===k)).join('')}</div>`
  tuning()
  return refresh(scrollPosition)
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
  const active = filters.deny.length + Number(!!filters.from) + Number(!!filters.to) + Number(!!filters.localArt)
  $('#tuning').innerHTML =
    `<div class="bar">
 ${select('genre',t('题材','Genre'),{'':t('全部题材','All genres'),...gs})}
 ${select('fear',t('恐怖程度','Horror'),fear)}
 ${select('min',t('评分','Rating'),{'':t('不限','Any'),r6:'6.0 +',r7:'7.0 +',r8:'8.0 +',r9:'9.0 +'})}
 ${page==='home'||seed&& !filters.q?'':select('sort',t('排序','Sort'),{'':t('智能推荐','For you'),popular:t('热度','Popular'),year:t('最新上映','Latest'),rating:t('评分最高','Top rated')})}
 <button class="more" data-expand aria-expanded="${expanded}">${t('更多筛选','Filters')}${active?' ('+active+')':''} ${expanded?'−':'＋'}</button>
 <button class="clear" data-reset>${t('重置','Reset')}</button></div>
 ${expanded?`<div class="drawer"><div class="bar"><b>${t('上映年份','Years')}</b>${['from','to'].map(k=>`<input type="number" min="1900" max="2099" data-filter="${k}" placeholder="${k==='from'?1900:new Date().getFullYear()}" aria-label="${k}" value="${esc(filters[k])}">`).join(' – ')}
 <label><input type="checkbox" data-filter="localArt" ${filters.localArt?'checked':''}> ${t('仅显示有本地海报的作品','Local posters only')}</label>
 ${page!=='list'?`<label><input type="checkbox" data-filter="${filters.q?'hideSearch':'hide'}" ${(filters.q?filters.hideSearch:filters.hide)?'checked':''}> ${t('隐藏看过和不喜欢的作品','Hide watched and disliked')}</label>`:''}</div>
 <b>${t('排除题材 · 可多选','Exclude genres')}</b><div class="pills deny">${Object.entries(gs).map(([k,v])=>btn('deny',k,v,filters.deny.includes(k))).join('')}</div>
 <small>${t('恐怖程度根据题材和剧情关键词估计，可能漏标。“完全避开”只保留未识别到恐怖元素的作品。','Intensity is estimated from genres and descriptions. Some scenes may be missed.')}</small></div>`:''}`
}
function titleNote(w) {
  const source = eng ? w.en_source : w.zh_source
  return ({mt:t('机翻','Machine translation'),ai:t('AI 译名','AI translation'),
    provisional:t('暂译','Provisional'),roman:t('音译','Romanized'),
    original:t('原名','Original title'),alias:t('别名','Alternate title')})[source] || ''
}

function badge(w) {
  const note = titleNote(w)
  return note ? `<span class="translation">${note}</span>` : ''
}
function plotText(w, details) {
  const chinese = details?.synopsis_zh || w.description_zh || ''
  const original = details?.synopsis || w.description || ''
  if (eng) return w.preview_en || original || chinese
  if (w.preview_zh) return w.preview_zh
  return /[一-鿿]/.test(chinese) ? chinese : original || chinese
}
function plot(w, details) {
  const text = plotText(w, details)
  if (w.plot_mt === (eng ? 'en' : 'zh')) {
    return t('机翻节选 · ', 'Machine-translated excerpt · ') + text
  }
  if ((eng && /^[一-鿿]/.test(text)) || (!eng && !/[一-鿿]/.test(text))) {
    return t('原文 · ', 'Original · ') + text
  }
  return text
}

const preferredArt = new Map()
function artwork(w) {
  const local = w.poster ? '/poster/' + w.work_id : ''
  const small = w.cover?.includes('image.tmdb.org/t/p/w342/') ? w.cover.replace('/w342/', '/w185/') : ''
  return [...new Set([preferredArt.get(w.work_id), local, w.cover, w.alternate, small, w.still]
    .filter(u => u && (/^https:\/\/(image\.tmdb\.org|images\.metahub\.space|img\d+\.doubanio\.com|static\.tvmaze\.com)\//.test(u) || u === local)))]
}

function fallback(w) {
  const theme = Number(w.work_id.match(/\d+$/)[0]) % 6
  return `<span aria-hidden="true" class="fallback art-${theme}"><strong>${esc(title(w))}</strong>
    <small>${esc(w.year)} · ${esc(category(w.category))}</small></span>`
}

function image(w, priority = false) {
  const sources = artwork(w)
  if (!sources.length) return `<span class="no-art">${t('暂无海报','No poster')}</span>`
  return `<img loading="${priority?'eager':'lazy'}" decoding="async" referrerpolicy="no-referrer"
    data-art="${esc(w.work_id)}" data-sources="${esc(JSON.stringify(sources))}"
    data-still="${esc(w.still || '')}" src="${esc(sources[0])}" alt="${esc(title(w))}">`
}
// Start a deadline only for covers near the viewport, never for offscreen lazy images.
const deadlines = new WeakMap()
function armDeadline(img) {
  clearTimeout(deadlines.get(img))
  deadlines.set(img, setTimeout(() => {
    if (!img.complete && img.isConnected) retryImage(img)
  }, 6500))
}
const visibleArt = new IntersectionObserver(entries => {
  for (const {target, isIntersecting} of entries) {
    if (isIntersecting && !target.complete) armDeadline(target)
    else clearTimeout(deadlines.get(target))
  }
}, { rootMargin: '240px' })
new MutationObserver(changes => {
  for (const change of changes) {
    for (const node of change.removedNodes) {
      node.querySelectorAll?.('img[data-art]').forEach(stopWatching)
    }
    for (const node of change.addedNodes) {
      node.querySelectorAll?.('img[data-art]').forEach(img => {
        if (img.isConnected && !img.complete) visibleArt.observe(img)
      })
    }
  }
}).observe(document.body, { childList: true, subtree: true })
function stopWatching(img) {
  clearTimeout(deadlines.get(img))
  visibleArt.unobserve(img)
}
function retryImage(img) {
  if (!img.isConnected || img.hidden) return
  const sources = JSON.parse(img.dataset.sources)
  const n = sources.indexOf(img.getAttribute('src')) + 1
  if (n && n < sources.length) {
    img.src = sources[n]
    armDeadline(img)
  } else {
    stopWatching(img)
    img.hidden = true
    img.parentElement.classList.add('missing')
    preferredArt.delete(img.dataset.art)
  }
}
document.addEventListener('error', e => {
  if (e.target.matches?.('img[data-art]')) retryImage(e.target)
}, true)
document.addEventListener('load', e => {
  const img = e.target
  if (!img.matches?.('img[data-art]')) return
  if (!img.isConnected) return
  if (img.naturalWidth < 40 || img.naturalHeight < 50) return retryImage(img)
  stopWatching(img)
  img.classList.add('ready')
  img.parentElement.querySelector('.fallback')?.setAttribute('hidden', '')
  const url = img.getAttribute('src')
  img.parentElement.classList.toggle('is-still', url === img.dataset.still)
  if (url !== img.dataset.still) preferredArt.set(img.dataset.art, url)
}, true)

function card(w) {
  const id = w.work_id;
  records.set(id, w)
  const flags = marks[id] || []
  const grouped = w.size > 1
  return `<article class="card" data-id="${id}">
 <div class="poster"><a class="open" href="/title/${id}" data-open="${id}">${fallback(w)}${image(w)}
 <span class="summary"><strong>${esc(title(w))}</strong><span>${esc(plot(w))}</span><em>${t('查看详情','Details')} →</em></span></a>
 ${w.rating?`<span class="score">★ ${w.rating.toFixed(1)}</span>`:''}
 <button class="save" data-mark="want" aria-label="${t('想看','Watchlist')}" aria-pressed="${flags.includes('want')}">${flags.includes('want')?'✓':'＋'}</button>
 ${grouped?`<button class="group" data-group="${id}">▤ ${t('系列','Series')} · ${w.size}</button>`:''}</div>
 <button class="name" data-open="${id}" title="${esc(title(w))}">${esc(title(w))}</button>
 ${badge(w)}
 <small>${w.year} · ${category(w.category)}${w.genres.filter(g=>g!=='animation').slice(0,1).map(g=>' · '+genres(g)).join('')}</small>
 ${w.why?`<p class="why">${esc(w.why)}</p>`:'' }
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
    hide: page !== 'list' && (filters.q ? filters.hideSearch : filters.hide),
    shelf: page === 'list' ? shelf : '',
    seed: filters.q ? '' : seed,
    second,
    mode,
    x,
    omit
  }
}

function explain(entry) {
  const why = (eng && entry.reason_en) || entry.reason
  return {
    ...entry.work,
    why
  }
}
const rail = entries => `<div class="rail">${entries.map(e=>card(explain(e))).join('')}</div>`

function showPick() {
  if (!picks.length) return
  dailyIndex = (dailyIndex + picks.length) % picks.length
  const w = explain(picks[dailyIndex]),
    id = w.work_id
  records.set(id, w)
  const saved = marks[id]?.includes('want')
  const others = picks.filter((_, i) => i !== dailyIndex)
  $('#highlights').innerHTML = `<div class="spot" data-id="${id}">
 <div class="spot-bg" aria-hidden="true">${image(w,true)}</div>
 <div class="caption">
 <div class="pickmeta">${[w.rating?'★ '+w.rating.toFixed(1):'',w.year,category(w.category),...w.genres.filter(g=>g!=='animation').slice(0,3).map(genres)].filter(Boolean).map(esc).join('　')}</div>
 <button data-open="${id}" class="picktitle">${esc(title(w))}</button>${badge(w)}
 <p class="pickwhy">${esc(w.why)}</p>
 <p class="pickplot">${esc(plot(w))}</p>
 <div class="actions">
 <button data-open="${id}" class="lime">${t('查看详情','View details')}　→</button>
 <button data-mark="want" aria-pressed="${!!saved}">${saved?'✓':'＋'} ${labels().want}</button></div></div>
 <a class="cover" href="/title/${id}" data-open="${id}">${fallback(w)}${image(w,true)}<span class="summary">${esc(plot(w))}</span></a>
 ${picks.length>1?`<div class="pickstep"><button data-pick="-1" aria-label="${t('上一部','Previous')}">‹</button><span>${dailyIndex+1} / ${picks.length}</span><button data-pick="1" aria-label="${t('下一部','Next')}">›</button></div>`:''}
 </div>${others.length?rail(others):''}`
}

function home(data, empty) {
  picks = data.daily
  $('#notice').innerHTML = ''
  $('#lanes').innerHTML = `<section id="highlights">${picks.length?'':empty}</section>` +
    data.channels.filter(c => c.items.length).map(c =>
      `<section class="channel"><div class="row-head"><h2>${esc(eng?c.label_en:c.label)}</h2><button class="link" data-genre="${esc(c.genre)}">${t('更多','Explore')} ${genres(c.genre)} →</button></div>${rail(c.items)}</section>`
      ).join('')
  showPick()
}

function restoreScroll(y) {
  if (typeof y === 'number') window.scrollTo(0, y)
}
async function refresh(scrollPosition) {
  let serial = ++req
  $('#error').textContent = ''
  $('#lanes').setAttribute('aria-busy', 'true')
  try {
    if (filters.from && filters.to && +filters.from > +filters.to) {
      $('#lanes').innerHTML = `<div class="empty">${t('开始年份不能晚于结束年份。','Start year must not exceed end year.')} <button data-reset>${t('重置筛选','Reset filters')}</button></div>`
      $('#notice').replaceChildren()
      $('#pager').replaceChildren()
      return
    }
    const p = params(),
      data = await post(page === 'home' ? 'home' : 'browse', p)
    if (serial !== req) return
    const empty =
      `<div class="empty">${page==='list'&&!Object.keys(marks).length?t('打开一部作品，标记想看、感兴趣或看过。','Open a title to start a list.'):t('没有匹配的作品，试试减少筛选条件或换用原名。','No matches. Try the original title or fewer filters.')} <button data-reset>${t('重置筛选','Clear filters')}</button></div>`
    $('#pager').innerHTML = ''
    if (page === 'home') home(data, empty)
    else if (data.lanes) {
      $('#notice').textContent = t('每部作品下方展示共同线索。', 'Shared features are shown below each title.')
      $('#lanes').innerHTML = Object.entries(data.lanes).map(([k, l]) =>
        `<h2>${k==='same'?t('同类佳作','Same format'):t('跨类发现','Across formats')}</h2>${l.items.length?grid(l.items.map(i=>({...i.work,cues:i.cues,why:i.cues.map(c=>[...c.tags.map(k=>eng?ui.themes[k]||k:k),...c.genres.map(genres),...c.words].slice(0,2).join(' · ')).filter(Boolean).join(' / ')}))):empty}`
      ).join('')
    } else {
      if (!data.items.length && offset > 0) {
        offset = 0;
        return refresh()
      }
      const msg = seed && filters.q ? t('打开作品后选择「加入双片推荐」', 'Open a title to add it as a second seed') :
        filters.q ? t('搜索结果', 'Search results') : page === 'list' ? labels()[shelf] : filters.sort ? t('片库',
          'Catalog') : t('浏览片库', 'Explore')
      $('#notice').innerHTML =
        `<b>${msg}</b><span>${data.matches.toLocaleString()} ${t('部作品',data.matches===1?'title':'titles')}${data.matches>data.total?t(' · 系列或重复条目已折叠',' · Collections and duplicates grouped'):''}</span>`
      $('#lanes').innerHTML = data.items.length ? grid(data.items) : empty
      if (data.total > 24) $('#pager').innerHTML =
        `<button data-step="-24" ${offset?'':'disabled'}>← ${t('上一页','Previous')}</button> ${1+offset/24} / ${Math.ceil(data.total/24)} <button data-step="24" ${offset+24<data.total?'':'disabled'}>${t('下一页','Next')} →</button>`
    }
  } catch (e) {
    if (req === serial) showError(e)
  } finally {
    if (req === serial) {
      $('#lanes').setAttribute('aria-busy', 'false');
      restoreScroll(scrollPosition)
      remember()
    }
  }
}

dialog.addEventListener('close', () => {
  if (!dialog.open) $('#panel').replaceChildren()
})
function sheet(content) {
  $('#panel').innerHTML =
    `<button class="close" data-close aria-label="${t('关闭','Close')}">×</button>${content}<div id="message" role="alert"></div>`
  if (!dialog.open) dialog.showModal()
  dialog.scrollTop = 0
}



function provider(name) {
  return eng ? ({'腾讯视频':'Tencent Video','爱奇艺':'iQIYI','优酷':'Youku','芒果 TV':'Mango TV',
    '哔哩哔哩':'Bilibili','JustWatch · 美国':'JustWatch · US','1905 电影网':'1905',
    '咪咕视频':'Migu','欢喜首映':'Huanxi','西瓜视频':'Xigua Video'})[name] || name : name
}

function watchSources(watch) {
  const groups = {
    official: t('平台作品页', 'Official pages'),
    availability: t('地区可用性', 'Availability by region'),
    search: t('平台搜片', 'Search providers')
  }
  return Object.entries(groups).map(([kind, label]) => {
    const links = watch.filter(l => l.kind === kind && /^https:\/\//.test(l.url))
    return links.length ?
      `<div class="providers"><small>${label}</small>${links.map(l=>`<a href="${esc(l.url)}" target="_blank" rel="noopener noreferrer">${esc(provider(l.label))} ↗</a>`).join('')}</div>` :
      ''
  }).join('')
}

function movieActions(w) {
  const id = w.work_id
  return `<div class="pills">${Object.entries(labels()).map(([k,v])=>btn('mark',k,v,(marks[id]||[]).includes(k))).join('')}
 <button data-library="${id}">＋ ${t('加入片单','Add to list')}</button></div>`
}

// Catalog entries mix ISO codes, English names and Chinese region lists.
const regions = new Map()
function regionName(raw) {
  if (!raw || !Intl.DisplayNames) return raw
  if (!regions.size) {
    const zh = new Intl.DisplayNames('zh-CN', {type:'region',fallback:'none'})
    const en = new Intl.DisplayNames('en', {type:'region',fallback:'none'})
    const letters = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
    for (const a of letters) for (const b of letters) {
      const code = a + b, pair = [zh.of(code), en.of(code)]
      if (pair[0] && pair[1]) for (const key of [code, ...pair]) regions.set(key, pair)
    }
    for (const [key, code] of Object.entries({'中国香港':'HK','中国台湾':'TW','中国澳门':'MO',
      '捷克':'CZ','United States of America':'US','Russian Federation':'RU','Turkey':'TR',
      'Hong Kong SAR China':'HK','South Korea':'KR'})) regions.set(key, regions.get(code))
    for (const pair of [['中国大陆','Mainland China'],['西德','West Germany'],['苏联','Soviet Union']]) {
      for (const key of pair) regions.set(key, pair)
    }
  }
  return raw.split(/[,/]/).map(s => s.trim()).map(k => regions.get(k)?.[eng ? 1 : 0] || k).join(' / ')
}

function movieMarkup(d) {
  const w = d.work,
    id = w.work_id
  const score = w.imdb_score ? 'IMDb' : w.tmdb_score ? 'TMDB' : t('豆瓣', 'Douban')
  const other = [...new Set([d.original_title, w.original_title, w.catalog_title, eng ? w.zh : w.title])]
    .filter(v => v && v !== title(w))
  const tv = w.category.endsWith('剧集')
  const info = [w.year, category(w.category), regionName(d.region || w.region), ...w.genres.map(genres),
    d.runtime ? (tv ? t('每集 ', 'Per episode ') : '') + d.runtime + t(' 分钟', ' min') : '',
    d.episodes ? d.episodes + t(' 集', ' episodes') : ''
  ].filter(Boolean)
  const cast = [
    [t('导演', 'Director'), d.directors],
    [t('主创', 'Creator'), d.creators],
    [t('演员', 'Cast'), d.cast]
  ]
  const synopsis = plot(w, d)
  const original = d.synopsis || d.synopsis_zh
  const showOriginal = original && plotText(w, d) !== original
  const links = watchSources(d.watch || [])
  const pins = [...w.tags, ...w.genres]
  return `<div class="movie-nav">
 <button class="link" data-back>← ${t('返回','Back')}</button>
 <button class="link" data-jump="related">${t('相关推荐','Related')} ↓</button>
 <button class="link" data-jump="discussion">${t('评论','Reviews')} ↓</button>
 <button class="link" data-share>${t('分享','Share')} ↗</button></div>
 <article class="movie-intro" data-id="${id}">
 <div class="movie-art"><div class="still">${fallback(w)}${image(w,true)}</div></div>
 <div class="movie-header">
 ${w.rating?`<div class="rating">★ ${w.rating.toFixed(1)} <small>${score}</small></div>`:''}
 <h1>${esc(title(w))}</h1>${badge(w)}
 ${other.length?`<details class="alias"><summary>${t('原名与别名','Original & alternate titles')}</summary>${other.map(esc).join(' · ')}</details>`:''}
 <p class="facts">${info.map(esc).join(' · ')}</p></div>
 <div class="featured-actions">
 <div id="myMarks">${movieActions(w)}</div>
 <div class="actions">
 <button class="primary" data-jump="related">${t('找相似','Find similar')} ↓</button>
 ${seed&&id!==seed?`<button data-second="${id}">${t('加入双片推荐','Pair with')} · ${esc(records.has(seed)?title(records.get(seed)):seed)}</button>`:''}
 <button data-similar="${id}">${t('双片推荐','Pair titles')} ＋</button>
 ${w.series?`<button data-group="${id}">${t('查看系列','View collection')} →</button>`:''}
 </div></div>
 <div class="movie-copy"><h2>${t('剧情简介','Synopsis')}</h2>
 <p class="synopsis">${esc(synopsis)}</p>
 ${showOriginal?`<details><summary>${t('查看完整原文','Full original synopsis')}</summary><p>${esc(original)}</p></details>`:''}
 <dl>${cast.filter(([,people])=>people?.length).map(([name,people])=>`<dt>${name}</dt><dd>${people.map(esc).join(' / ')}</dd>`).join('')}</dl>
 <a class="credits" rel="noopener noreferrer" target="_blank" href="${esc(d.credits_url||'https://www.imdb.com/find/?s=tt&q='+encodeURIComponent(w.title))}">${d.credits_url?t('查看演职员表','Cast and crew'):t('在 IMDb 查找演职员资料','Look up credits on IMDb')} ↗</a></div>
 ${links?`<div class="watch"><h2>${t('观看途径','Where to watch')}</h2>${links}<small>${t('搜片链接会打开平台搜索页，能否播放以当地平台为准。','Search links open provider results. Availability depends on your region.')}</small></div>`:''}
 </article>
 <section id="related">
 <div class="row-head"><h2>${t('相关推荐','Related titles')}</h2>
 <label class="range">${t('贴近原作','Closer')}<input type="range" id="spread" min="0" max="100" step="5" value="${Math.round(spread*100)}" aria-label="${t('发散程度','Exploration')}">${t('跨题材探索','Explore further')}</label></div>
 ${pins.length?`<div class="pills pins"><span>${t('保留一条线索','Keep a thread')}</span>${btn('pin','',t('不限','Any'),!anchor)}${pins.map(k=>btn('pin',k,w.tags.includes(k)?(eng?ui.themes[k]||k:k):genres(k),anchor===k)).join('')}</div>`:''}
 <div id="matches" aria-live="polite"></div></section>
 <div id="discussion"></div>`
}

async function related() {
  const id = movieId,
    serial = ++relatedRequest,
    target = $('#matches')
  if (page !== 'detail' || !target) return
  target.setAttribute('aria-busy', 'true')
  if (!target.firstChild) target.textContent = t('正在寻找相关作品…', 'Finding related titles…')
  try {
    // A selected genre or film format should not defeat cross-genre discovery.
    // Keep negative filters (such as avoiding horror) from the visitor's search.
    const payload = {
      ...params(),
      id,
      anchor,
      x: spread,
      seed: '',
      second: '',
      omit: [],
      genre: '',
      category: '',
      shelf: '',
      hide: filters.hide,
      q: '',
      offset: 0,
      sort: ''
    }
    const data = await post('related', payload)
    if (serial !== relatedRequest) return
    target.innerHTML = data.items.length ? grid(data.items.map(explain)) :
      `<p>${t('这些条件下没有更多作品，可以取消保留的线索或调整筛选。','Try a different thread or broader filters.')}</p>`
  } catch (e) {
    if (serial === relatedRequest) target.textContent = e.message
  } finally {
    if (serial === relatedRequest) target.setAttribute('aria-busy', 'false')
  }
}
async function renderMovie(id, scrollPosition) {
  const serial = ++req
  const target = $('#movie')
  target.innerHTML = `<div class="empty">${t('加载影片资料…','Loading title…')}</div>`
  try {
    const d = await post('detail', {
      id
    })
    if (serial !== req) return
    records.set(id, d.work)
    document.title = title(d.work) + ' (' + d.work.year + ') · Screen Atlas'
    const description = $('meta[name="description"]')
    if (description) description.content = plot(d.work).slice(0, 160)
    target.innerHTML = movieMarkup(d)
    if (lastVisited !== id) {
      lastVisited = id
      Promise.resolve(socialHistory(id)).catch(showError)
    }
    const notes = Promise.resolve(socialDetails(id)).catch(showError)
    await related()
    if (scrollPosition) {
      await notes;
      if (serial === req) restoreScroll(scrollPosition)
    }
  } catch (e) {
    if (serial !== req) return
    target.innerHTML =
      `<div class="empty">${esc(e.message)} <button data-back>${t('返回','Back')}</button></div>`
  }
}
async function collection(id) {
  const w = records.get(id)
  const serial = req
  const data = await post('browse', {
    ...params(),
    category: page === 'detail' ? '' : filters.category,
    genre: page === 'detail' ? '' : filters.genre,
    shelf: '',
    hide: false,
    seed: '',
    group: w.series,
    sort: '',
    offset: 0,
    q: ''
  })
  if (serial !== req) return
  sheet(
    `<small>${t('系列作品 · 按上映年份排列','Collection · Release order')}</small><h2>${esc((eng?w.series_en:w.series_zh)||w.series)} · ${data.total}</h2>${grid(data.items)}`
  )
}


function resetPage(next) {
  page = next
  movieId = anchor = ''
  dailyIndex = 0
  spread = .35
  topicOpen = false
  filters = defaults();
  offset = 0;
  seed = second = '';
  omit = [];
  expanded = false
}


let started = false

function session(result) {
  if (user !== result.name) {
    delete ui.study; delete ui.benchmark
    $('#other').replaceChildren()
    $('#libraryTop').replaceChildren()
    $('#panel').replaceChildren()
    lastVisited = ''
  }
  user = result.name || ''
  marks = user ? result.marks : guest()
  administrator = !!result.admin
  dialog.close()
  socialStart(result)
  if (!started) {
    started = true;
    const state = history.state
    if (state?.seed) {
      get('works', {ids:[state.seed, state.second].filter(Boolean).join(',')}).then(rows => {
        for (const w of rows) records.set(w.work_id, w)
        if (page === 'catalog' && seed === state.seed) layout(scrollY)
      }).catch(showError)
    }
    restore(state)
    remember()
  } else {
    if (page === 'admin' && !administrator) resetPage('home')
    layout()
  }
}
let pendingMarks = Promise.resolve()
function mark(id, k) {
  const owner = user
  const action = pendingMarks.then(() => {
    if (owner === user) return saveMark(id, k)
  })
  pendingMarks = action.catch(() => {})
  return action
}
async function saveMark(id, k) {
    const owner = user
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
    if (user) {
      const updated = await post('mark', {
      name: user,
      key: id,
      flags: [...f]
      })
      if (owner !== user) return
      marks = updated.marks
    } else {
      if (f.size) marks[id] = [...f];
      else delete marks[id]
      storePreference('atlas-guest', JSON.stringify(marks))
    }

    document.querySelectorAll('.card').forEach(el => {
      if (el.dataset.id === id) el.outerHTML = card(records.get(id))
    })
    if (!dialog.open) toast((f.has(k) ? t('已标记', 'Added') : t('已取消', 'Removed')) + ' · ' + labels()[k])
    if (page === 'list') layout()
    else if (page === 'detail') {
      if (movieId === id && $('#myMarks')) $('#myMarks').innerHTML = movieActions(records.get(id))
      related()
    } else if (page !== 'admin') refresh()
}

function update() {
  offset = 0;
  omit = [];
  layout()
}
async function shareLink() {
  try {
    await navigator.clipboard.writeText(location.href);
    toast(t('链接已复制', 'Link copied'))
  } catch {
    sheet(`<h2>${t('分享链接','Share link')}</h2><input id="copylink" value="${esc(location.href)}" readonly>`);
    $('#copylink').select()
  }
}
document.addEventListener('click', async e => {
  if (e.target === dialog) {
    dialog.close();
    return
  }
  const b = e.target.closest('button,a[data-open]')
  if (!b) return
  const d = b.dataset
  try {
    if ('close' in d) return dialog.close()
    if (b.id === 'account') return await socialAccount()
    if (b.id === 'lang') {
      eng = !eng
      storePreference('atlas-lang', eng ? 'en' : 'zh')
      layout(scrollY)
      return
    }
    if (d.page) return navigate(d.page)
    if (d.open) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      return detail(d.open)
    }
    if (d.group) return await collection(d.group)
    if (d.mark) return await mark(b.closest('[data-id]').dataset.id, d.mark)
    if (d.library) return await socialSave(d.library)
    if ('pick' in d) {
      dailyIndex += Number(d.pick);
      showPick();
      return
    }
    if ('topics' in d) {
      topicOpen = !topicOpen;
      $('#facets').hidden = !topicOpen;
      b.setAttribute('aria-expanded', topicOpen);
      b.textContent = t('筛选', 'Filters') + (topicOpen ? ' −' : ' ＋');
      return
    }
    if (d.genre) return navigate('catalog', {
      ...filters,
      genre: d.genre
    })
    if ('back' in d) return history.state?.depth ? history.back() : navigate('home')
    if ('share' in d) return await shareLink()
    if ('jump' in d) return document.getElementById(d.jump)?.scrollIntoView({
      block: 'start'
    })
    if ('pin' in d) {
      anchor = anchor === d.pin ? '' : d.pin
      document.querySelectorAll('[data-pin]').forEach(el => el.setAttribute('aria-pressed', anchor ===
        el.dataset.pin))
      return await related()
    }
    if (d.similar || d.second) {
      remember()
      if (d.similar) {
        seed = d.similar;
        second = ''
      } else second = d.second
      page = 'catalog';
      filters.q = '';
      filters.category = '';
      filters.genre = '';
      filters.sort = '';
      offset = 0;
      omit = []
      pushRoute()
      if (d.similar) $('#query').focus({
        preventScroll: true
      })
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
      if (filters.genre === d.deny) filters.genre = ''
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
  if (k === 'genre' && filters.deny.includes(el.value)) {
    filters.deny = filters.deny.filter(v => v !== el.value)
    tuning()
  }
  offset = 0;
  omit = [];
  refresh()
})
document.addEventListener('input', e => {
  if (e.target.id === 'spread') {
    spread = Number(e.target.value) / 100
    clearTimeout(nearbyTimer)
    nearbyTimer = setTimeout(related, 130)
    return
  }
  if (e.target.id !== 'query' || e.isComposing) return
  if (page !== 'catalog') {
    const text = e.target.value
    remember()
    if (page !== 'home') resetPage('catalog')
    page = 'catalog'
    filters.q = text.trim()
    pushRoute()
    return
  }
  filters.q = e.target.value.trim();
  offset = 0;
  omit = [];
  clearTimeout(timer);
  req++;
  timer = setTimeout(() => {
    if (page === 'catalog') {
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
document.addEventListener('compositionend', e => {
  if (e.target.id === 'query') e.target.dispatchEvent(new Event('input', { bubbles: true }))
})
init().catch(e => {
  showError(e)
  const retry = document.createElement('button')
  retry.textContent = t('重新加载','Retry')
  retry.onclick = () => location.reload()
  $('#error').append(' ', retry)
})
