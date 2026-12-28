"use strict";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
} [c]));
const dialog = $('#sheet'),
  seeds = ['jw_tm92641', 'jw_ts4', 'jw_tm134967', 'jw_ts3371'];
let eng = false,
  page = 'home',
  ui, presets, current, secondary = '',
  seed = seeds[0],
  mode = 'discovery',
  level = .5,
  min = 6,
  avoid = false;
let historySet = new Set(),
  saved = [],
  watched = [],
  request = 0,
  searches = 0,
  records = new Map();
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

function save() {
  try {
    localStorage.setItem('atlas-saved', JSON.stringify(saved));
    localStorage.setItem('atlas-watched', JSON.stringify(watched))
  } catch {}
}
// Geometry is seeded by the title ID, so changing the order never changes a cover.
function art(w, wide = false) {
  const n = Number(w.work_id.replace(/\D/g, '')),
    variant = n % 5;
  const colors = [
    ['#292144', '#ad8aff', '#e5ff9a'],
    ['#43243b', '#ec7857', '#ffd7a4'],
    ['#092d3b', '#20a999', '#ffe191'],
    ['#402044', '#d75891', '#ffc9a4'],
    ['#202852', '#678afa', '#c6e6ff'],
    ['#441d18', '#db4430', '#ffc05f']
  ][Math.floor(n / 7) % 6];
  const [bg, mid, light] = wide ? ['#31235e', '#8569ef', '#dfef9d'] : colors;
  const layers = (size, fn) => Array.from({
    length: size
  }, (_, i) => fn(i)).join('');
  const design = [
    layers(11, i =>
      `<rect x="${9+i*4}" y="${9+i*4}" width="${102-i*8}" height="${102-i*8}" transform="rotate(${i*4} 60 60)" fill="none" stroke="${mid}" stroke-width="2.3"/>`
      ),
    layers(14, i =>
      `<ellipse rx="${13+i*3}" ry="52" cx="60" cy="60" stroke="${mid}" stroke-width="1.6" transform="rotate(${i*6} 60 60)" fill="none"/>`
      ),
    layers(10, i =>
      `<path d="M-5 ${8+i*9}Q30 ${110+i*3} 64 ${42+i*5}T135 ${50+i*6}" stroke="${mid}" stroke-width="3" fill="none"/>`
      ),
    layers(17, i =>
      `<path d="M${i*10-30} 115 L${52+i} 47 L${i*10-20} -8" fill="none" stroke="${mid}" stroke-width="3"/>`
      ),
    layers(11, i =>
      `<circle cx="${43+i*2}" cy="57" r="${12+i*4}" stroke="${mid}" stroke-width="2" fill="none"/>`)
  ];
  return `<svg viewBox="${wide?'0 0 177 68':'0 0 120 150'}" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><rect width="200" height="170" fill="${bg}"/><g transform="${wide?'translate(60 -26)':'rotate('+(n%51-25)+' 60 60)'}">${design[variant]}<circle cx="${38+n%48}" cy="${31+n%36}" r="${6+n%11}" fill="${light}"/></g></svg>`;
}

function poster(w, score = false) {
  const cover = w.poster ? `<img loading="lazy" src="/poster/${w.work_id}" alt="">` :
    `${art(w)}<span class="serial">SA / ${w.year}</span><b>${esc(w.title)}</b>`;
  return `<span class="poster">${cover}${score&&w.imdb_score?`<span class="badge">★ ${w.imdb_score}</span>`:''}</span>`;
}

function nav() {
  document.documentElement.lang = eng ? 'en' : 'zh-CN';
  $('#tabs').innerHTML = [
      ['home', t('发现影片', 'Discover')],
      ['saved', t('想看', 'Watchlist') + ' ' + saved.length],
      ['lab', t('实验室', 'Lab')]
    ].map(([id, label]) => `<button data-page="${id}" class="${id===page?'active':''}">${label}</button>`)
    .join('');
  $('#search').innerHTML =
    `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="7"/><path d="m15 15 6 6"/></svg><span>${t('搜索片名或别名','Search titles')}</span>`;
  $('#search').ariaLabel = t('搜索片名或别名', 'Search titles');
  $('#lang').textContent = t('EN', '中文');
  $('#foot').innerHTML =
    `Screen Atlas　 /　${ui.count.toLocaleString()} ${t('部作品 · 评分为历史快照，部分中文片名为暂译。想看和已看仅保存在此浏览器。','titles · Historical ratings. Preferences stay in this browser.')}`;
}

function renderControls() {
  const options = Object.keys({
    discovery: 1,
    baseline: 1,
    vector: 1,
    diverse: 1
  });
  const tunable = ['discovery', 'diverse'].includes(mode);
  $('#tuning').innerHTML =
    `<select id="mode" aria-label="Strategy">${options.map(m=>`<option value="${m}" ${mode===m?'selected':''}>${method(m)}</option>`).join('')}</select>
 <div class="range"><span>${t('相似','Similar')}</span><input aria-label="Exploration" type="range" min="0" max="100" step="5" id="level" value="${100*level}" ${tunable?'':'disabled'}><span>${t('探索','Explore')} <output>${tunable?Math.round(100*level):'—'}</output></span></div>
 <select id="min" aria-label="IMDb">${[0,6,7,8,9].map(n=>`<option value="${n}" ${n===min?'selected':''}>${n?'IMDb ≥ '+n+'.0':t('不限评分','All ratings')}</option>`).join('')}</select>
 <label class="check"><input type="checkbox" id="avoid" ${avoid?'checked':''}>${t('避开恐怖','No horror')}</label>
 <button class="refresh push" id="more">↻　${t('换一批','Refresh')}</button><button id="reset">${t('重置已看与筛选','Reset filters & history')}</button>`;
  $('#level').oninput = e => $('output').textContent = e.target.value;
  $('#tuning').onchange = () => {
    mode = $('#mode').value;
    level = Number($('#level').value) / 100;
    min = Number($('#min').value);
    avoid = $('#avoid').checked;
    load()
  };
  $('#more').onclick = () => {
    for (const id of records.keys()) historySet.add(id);
    load()
  };
  $('#reset').onclick = () => {
    historySet.clear();
    watched = [];
    save();
    mode = 'discovery';
    level = .5;
    min = 6;
    avoid = false;
    load()
  };
}

function cues(c) {
  return [...c.tags.map(k => eng ? ui.themes[k] : k), ...c.words, ...c.genres.map(g => eng ? g : ui.genres[
    g])].filter(Boolean);
}

function card(entry) {
  const w = entry.work,
    id = w.work_id,
    added = saved.includes(id);
  records.set(id, entry);
  const reason = entry.cues?.map(c => cues(c).slice(0, 2).join(' · ') || t('内容向量关联', 'Feature match')).join(
    '  ×  ');
  return `<article class="card"><button class="show" data-show="${id}">${poster(w,true)}<h3>${esc(title(w))}</h3><small>${w.year}　·　${category(w.category)}</small>${reason?`<p class="reason">${esc(reason)}</p>`:''}</button><button class="bookmark ${added?'in':''}" data-save="${id}" aria-label="${t('想看','Watchlist')} ${esc(title(w))}" aria-pressed="${added}">${added?'✓':'+'}</button></article>`;
}

function hero() {
  const a = current.seeds[0],
    b = current.seeds[1];
  $('#featured').innerHTML =
    `<div class="strip"><span class="label">${t('快速选片','Quick picks')}</span>${presets.map(w=>`<button data-seed="${w.work_id}" class="${w.work_id===seed?'active':''}">${esc(title(w))}</button>`).join('')}</div>
 <div class="hero"><div class="art">${art(a,true)}</div>${a.poster?poster(a):''}<div class="hero-copy"><div class="eyebrow">${b?'Double feature':'Now exploring'}</div><h1>${esc(title(a))}${b?' × '+esc(title(b)):''}</h1>
 <p class="sub">${b?t('结合两部作品的共同线索，按第一部作品划分同类与跨类。','Matched to both titles, grouped relative to the first.'):esc([eng?'':a.title,a.year,category(a.category),...a.genres.map(g=>eng?g:ui.genres[g])].filter(Boolean).join('　·　'))}</p>
 <button id="pair">${b?t('移除第二部','Remove second'):t('＋ 加入另一部','＋ Add second title')}</button><button id="about">${t('影片详情','Details')}</button></div></div>`;
  $('#pair').onclick = () => b ? choose(seed) : search(true);
  $('#about').onclick = () => detail({
    work: a
  });
}
async function load() {
  const tick = ++request;
  nav();
  $('#discover').hidden = page !== 'home';
  $('#other').hidden = page === 'home';
  $('#error').textContent = '';
  try {
    if (page === 'lab') return lab();
    if (page === 'saved') {
      const items = await get('works', {
        ids: [...saved].reverse().join(',')
      });
      if (tick !== request) return;
      records.clear();
      $('#other').innerHTML =
        `<div class="top"><h2>${t('我的想看片单','Watchlist')}</h2></div><div class="grid">${items.map(work=>card({work})).join('')||t('用影片右上角的 + 收藏。','Use + on a title to save it.')}</div>`;
      return;
    }
    renderControls();
    $('#lanes').setAttribute('aria-busy', 'true');
    $('#notice').textContent = t('正在匹配…', 'Matching…');
    const next = await get('recommend', {
      id: seed,
      second: secondary,
      x: level,
      mode,
      min,
      avoid: Number(avoid),
      exclude: [...watched, ...historySet].join(',')
    });
    if (tick !== request) return;
    const compare = current && current.seeds.map(x => x.work_id).join() == next.seeds.map(x => x.work_id)
      .join();
    const before = new Set(Object.values(current?.lanes || {}).flatMap(l => l.items.map(x => x.work
      .work_id)));
    current = next;
    hero();
    records.clear();
    $('#lanes').innerHTML = ['same', 'cross'].map((key, i) => {
      const group = next.lanes[key];
      return `<section><div class="top"><h2><i>0${i+1}</i>${i?t('跨类发现','Across formats'):t('同类佳作','Same format')}</h2><p>${i?t('电影与剧集、真人与动画之间的延伸','A different medium or format'):t('作品形态与表现形式均相同','Same medium and format')}</p></div>
 <div class="grid">${group.items.map(card).join('')||t('没有匹配，请放宽筛选。','No matches. Try fewer filters.')}</div></section>`;
    }).join('');
    const fresh = [...records.keys()].filter(k => !before.has(k)).length;
    $('#notice').textContent = (compare ? t('新增 ' + fresh + ' 部　·　', 'New picks ' + fresh + '  ·  ') : '') +
      t('共推荐 ' + records.size + ' 部，点击影片查看推荐依据。', 'Showing ' + records.size +
        ' titles. Select one to see the evidence.');
  } catch (e) {
    if (tick === request) $('#error').textContent = e.message
  } finally {
    if (tick === request) $('#lanes').setAttribute('aria-busy', 'false')
  }
}

function modal(name, html) {
  $('#panel').innerHTML =
    `<div class="top"><h2>${name}</h2><button class="close" aria-label="Close">×</button></div>${html}`;
  $('.close').onclick = () => dialog.close();
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
}

function choose(id, other = '') {
  seed = id;
  secondary = other;
  historySet.clear();
  page = 'home';
  dialog.close();
  load();
  window.scrollTo(0, 0);
}

function detail({
  work: w,
  cues: why
}) {
  const plot = eng ? w.description : w.description_zh;
  const match = (why || []).map((c, i) =>
    `<p><b>${esc(title(current.seeds[i]))}</b>　${esc(cues(c).join(' · ')||t('向量或主创特征相近，未命中共同主题。','Feature match without a shared theme.'))}</p>`
    ).join('');
  modal(t('影片详情', 'Title details'), `<div class="details">${poster(w)}<div><h2>${esc(title(w))}</h2><small>${esc(w.title)} · ${w.year} · ${esc(w.region)}</small>
 <p>IMDb ${w.imdb_score??'—'}　 TMDB ${w.tmdb_score??'—'}</p>
 <p>${esc([...w.genres.map(g=>eng?g:ui.genres[g]),...w.tags.map(k=>eng?ui.themes[k]:k)].join(' · '))}</p>
 ${plot?`<p>${esc(plot)}</p>${eng?'':'<small>中文简介含机器翻译</small>'}`:''}</div></div>
 ${match?`<div class="explain"><b>${t('共同线索','Shared cues')}</b>${match}<small>${t('来自题材、主题词和简介关键词，供核对内容关联。','Shared genres, themes and keywords.')}</small></div>`:''}
 <div class="actions"><button class="primary" data-seed="${w.work_id}">${t('以此片为起点','Explore from here')}</button><button data-save="${w.work_id}">${saved.includes(w.work_id)?t('移出想看','Unsave'):t('＋ 想看','Save')}</button>
 ${why?`<button id="watched">${t('已看过','Already seen')}</button>`:''}</div>`);
  if (why) $('#watched').onclick = () => {
    watched = [...new Set([...watched, w.work_id])].slice(-200);
    save();
    dialog.close();
    load()
  };
}

function search(pair = false) {
  let offset = 0;
  modal(pair ? t('选第二部影片', 'Add a second title') : t('搜索与浏览', 'Find a title'),
    `<div class="row"><input id="q" class="field" placeholder="${t('输入片名或别名','Title or alias')}"><select id="cat">${['','真人电影','真人剧集','动画电影','动画剧集'].map(c=>`<option value="${c}">${c?category(c):t('全部类型','All formats')}</option>`).join('')}</select></div><div class="results"></div><div id="extra"></div>`
    );
  async function lookup() {
    const tick = ++searches;
    try {
      const data = await get('search', {
        q: $('#q').value,
        category: $('#cat').value,
        offset
      });
      if (tick !== searches || !$('.results')) return;
      const list = data.items.filter(w => !pair || w.work_id !== seed);
      $('.results').innerHTML = list.map(w =>
        `<button data-${pair?'second':'seed'}="${w.work_id}">${poster(w)}<span><strong>${esc(title(w))}</strong><small>${esc(w.title)}　·　${w.year}　·　${category(w.category)}</small></span></button>`
        ).join('') || t('没有其他符合条件的作品', 'No other matches');
      $('#extra').innerHTML =
        `<button id="prev" ${offset?'':'disabled'}>←</button>　${Math.floor(offset/20)+1} / ${Math.max(1,Math.ceil(data.total/20))}　<button id="next" ${offset+20>=data.total?'disabled':''}>→</button>`;
      $('#prev').onclick = () => {
        offset -= 20;
        lookup();
        dialog.scrollTop = 0
      };
      $('#next').onclick = () => {
        offset += 20;
        lookup();
        dialog.scrollTop = 0
      };
    } catch (e) {
      if ($('.results')) $('.results').textContent = e.message
    }
  }
  $('#q').oninput = $('#cat').onchange = () => {
    offset = 0;
    lookup()
  };
  $('#q').focus();
  lookup();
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
document.addEventListener('click', e => {
  const b = e.target.closest('button');
  if (!b) return;
  const d = b.dataset;
  if (d.page) {
    page = d.page;
    load()
  }
  if (d.seed) choose(d.seed);
  if (d.second) choose(seed, d.second);
  if (d.show) detail(records.get(d.show));
  if (d.save) {
    const id = d.save;
    saved = saved.includes(id) ? saved.filter(k => k !== id) : [...saved, id].slice(-200);
    save();
    nav();
    if (dialog.open) dialog.close();
    if (page === 'saved') load();
    else
      for (const mark of document.querySelectorAll('.bookmark')) {
        const on = saved.includes(mark.dataset.save);
        mark.textContent = on ? '✓' : '+';
        mark.classList.toggle('in', on);
        mark.setAttribute('aria-pressed', String(on));
      }
  }
});
dialog.onclick = e => {
  if (e.target === dialog) dialog.close()
};
$('#lang').onclick = () => {
  if (ui) {
    eng = !eng;
    load()
  }
};
$('#search').onclick = () => {
  if (ui) search()
};
saved = safeRead('saved');
watched = safeRead('watched');
Promise.all([get('info'), get('works', {
  ids: seeds.join(',')
})]).then(([info, start]) => {
  ui = info;
  presets = start;
  load()
}).catch(e => $('#error').textContent = e.message);
