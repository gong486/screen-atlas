"use strict";
let viewer, pendingListKey = '',
  commentPage = 0,
  adminPage = 0

function socialStart(me) {
  viewer = me
  commentPage = adminPage = 0
  pendingListKey = ''
}

function actionButton(op, txt, id = '', cls = '') {
  return `<button type="button" class="${cls}" data-social="${op}" data-value="${esc(id)}">${esc(txt)}</button>`
}

function persona(p) {
  return `<div class="persona"><strong>${esc(p.avatar||Array.from(p.nickname||'?')[0])}</strong><div><b>${esc(p.nickname)}</b>${p.bio?`<p>${esc(p.bio)}</p>`:''}</div></div>`
}

function authForm(action = 'login') {
  const isNew = action === 'register',
    bind = action === 'bind'
  const mail = viewer.auth.mail,
    code = bind || action === 'email_login' || (isNew && mail !== 'off')
  const labels = {
    login: t('密码登录', 'Password'),
    register: t('注册', 'Sign up'),
    email_login: t('验证码登录', 'Email code'),
    bind: t('绑定邮箱', 'Link email')
  }
  const tabs = mail === 'off' ? ['login', 'register'] : ['login', 'email_login', 'register']
  sheet(
    `<h2>${bind?labels.bind:'Screen Atlas'}</h2>
 ${bind?'':`<div class="socialRow">${tabs.map(k=>actionButton('auth',labels[k],k,k===action?'chosen':'')).join('')}</div>`}
 <form class="socialForm" id="auth" data-op="${action}">
 ${isNew||action==='login'?`<label>${t('用户名','Username')}<input name="name" autocomplete="username" required minlength="2" maxlength="24"></label>
 <label>${t('密码','Password')}<input type="password" autocomplete="${isNew?'new':'current'}-password" name="password" minlength="8" maxlength="128" required placeholder="${t('至少 8 位','8+ characters')}"></label>`:''}
 ${code?`<label>${t('邮箱','Email')}<input type="email" name="email" autocomplete="email" maxlength="254" required></label>
 <div class="socialRow"><input aria-label="${t('验证码','Code')}" placeholder="${t('6 位验证码','6-digit code')}" name="code" inputmode="numeric" autocomplete="one-time-code" required pattern="[0-9]{6}">${actionButton('code',t('发送验证码','Send code'),bind?'bind':isNew?'register':'login')}</div><small id="codeStatus"></small>`:''}
 <button class="primary">${labels[action]}</button></form>
 <small>${viewer.auth.requireEmail?t('注册需验证邮箱。管理员请使用邮箱验证码登录。','Verify your email to register. Admins use email codes.'):t('仅限本机。访客与账号的片单单独保存，请使用独立密码。','Local accounts only. Guest lists stay separate. Choose a unique password.')}
 ${mail==='console'?t('开发模式的验证码显示在启动终端。','Development codes appear in the terminal.'):''}</small>
 <p class="fineprint">${t('登录 Cookie 用于保持会话。浏览偏好默认关闭，可在个人资料中选择。','A cookie keeps you signed in. Viewing history is off by default.')}</p>`
    )
}

function socialAccount() {
  if (!user) return authForm()
  const p = viewer.profile
  sheet(
    `${persona(p)}
 <div class="socialRow">${actionButton('lists',t('我的片单','My lists'))}
 ${viewer.admin?actionButton('admin',t('管理中心','Admin center')):''}
 ${actionButton('logout',t('退出登录','Sign out'))}</div>
 <form class="socialForm" data-op="profile">
 <label>${t('昵称','Nickname')}<input name="nickname" maxlength="24" value="${esc(p.nickname)}" required></label>
 <label>${t('文字头像','Initials or emoji')}<input name="avatar" maxlength="8" placeholder="🎞" value="${esc(p.avatar)}"></label>
 <label>${t('个人简介','About you')}<textarea name="bio" maxlength="200" rows="2">${esc(p.bio)}</textarea></label>
 <label class="choice"><input type="checkbox" name="consent" ${p.consent?'checked':''}>${t('允许记录浏览并参与共同偏好推荐','Use viewing history and contribute to shared recommendations')}</label>
 <small>${t('开启后，近 90 天的浏览、片单和标记用于偏好统计。关闭后清除浏览记录并退出共同偏好统计。公开评分仍计入口碑。','Keep recent views for 90 days. Turning this off removes views and excludes your lists and marks from shared preferences. Public ratings still count.')}</small>
 <button class="primary">${t('保存资料','Save changes')}</button></form>
 ${p.email?`<small>${esc(p.email)}</small>`:viewer.auth.mail!=='off'?actionButton('auth',t('绑定邮箱','Link email'),'bind'):''}`
    )
}
async function socialLibrary() {
  const root = $('#libraryTop')
  if (!root) return
  root.hidden = false
  root.innerHTML = user ?
    `<div class="profileBox"><div class="socialRow">${persona(viewer.profile)} ${actionButton('new',t('＋ 新建片单','＋ New list'))}</div>
 <div class="customLists">${viewer.lists.map(l=>`<button data-social="list" data-value="${l.id}"><span class="listArt"></span><span><b>${esc(l.title)}</b><small>${l.items.length} ${t('部','titles')}</small></span></button>`).join('')}</div></div>` :
    `<div class="socialRow">${actionButton('auth',t('登录后创建自定义片单','Sign in to create custom lists'),'login')}</div>`
  if (!user || !viewer.lists.length) return
  const lists = viewer.lists
  const ids = [...new Set(lists.flatMap(l => l.items.slice(0, 3)))]
  if (!ids.length) return
  const items = await get('works', {
    ids: ids.join(',')
  })
  if (page !== 'list' || viewer.lists !== lists) return
  for (const work of items) records.set(work.work_id, work)
  for (const list of lists) {
    const target = root.querySelector('[data-value="' + list.id + '"] .listArt')
    if (target) target.innerHTML = list.items.slice(0, 3).reverse().map(k => records.get(k)).filter(Boolean)
      .map(w => `<span data-id="${w.work_id}" data-initial="${esc(Array.from(title(w))[0])}">${image(w)}</span>`).join('')
  }
}

function editList(l) {
  sheet(`<h2>${l?t('编辑片单','Edit list'):t('新建片单','New list')}</h2><form class="socialForm" data-op="${l?'list_edit':'list_create'}" data-list="${l?.id||''}">
 <label>${t('片单名称','Name')}<input name="title" required maxlength="50" placeholder="${t('例如，雨天想重看的电影','For a rainy day')}" value="${esc(l?.title||'')}"></label>
 <label>${t('片单介绍','Description')}<textarea rows="3" name="description" maxlength="240">${esc(l?.description||'')}</textarea></label>
 <button class="primary">${t('保存','Save')}</button></form>`)
}

function socialSave(id) {
  if (!user) return authForm()
  sheet(`<h2>${t('收藏到片单','Save to list')}</h2>
 <div class="chooseLists">${viewer.lists.map(l=>actionButton('toggle',`${l.items.includes(id)?'✓':'＋'}  ${l.title} · ${l.items.length}`,l.id,l.items.includes(id)?'chosen':'')).join('')}</div>
 ${actionButton('new',t('创建新片单','New list'),id)}`)
  $('#panel').dataset.work = id
}
async function openList(id) {
  const l = viewer.lists.find(l => l.id === id)
  if (!l) return
  const items = l.items.length ? await get('works', {
    ids: l.items.join(',')
  }) : []
  if (page !== 'list' || !viewer.lists.includes(l)) return
  sheet(`<h2>${esc(l.title)}</h2><p>${esc(l.description)}</p><div class="socialRow">${actionButton('edit',t('编辑','Edit'),id)}${actionButton('delete',t('删除片单','Delete list'),id)}</div>
 <div class="grid">${items.map(w=>`<div>${card(w)}${actionButton('remove',t('移出片单','Remove'),w.work_id,'subtle')}</div>`).join('')}</div>
 ${items.length?'':t('打开作品详情，选择收藏到这份片单。','Save a title here from its details page.')}`)
  $('#panel').dataset.list = id
}
async function socialHistory(id) {
  if (viewer?.profile?.consent) await post('view', {
    key: id
  })
}

function reviewRow(c, admin = false) {
  return `<article class="review">${admin?`<button data-open="${esc(c.key)}">${esc(eng?c.title_en:c.title)}</button>`:''}
 ${persona(c)}<small><span>${'★'.repeat(c.rating)}</span>　${new Date(c.created*1000).toLocaleDateString(eng?'en-US':'zh-CN')}</small>
 <p>${esc(c.text)}</p>${admin?actionButton(c.hidden?'unhide':'hide',c.hidden?t('恢复显示','Restore'):t('隐藏','Hide'),c.id):''}</article>`
}

function pageBtns(prefix, index, size, total) {
  return `<div class="socialRow">${index?actionButton(prefix,t('上一页','Previous'),index-size):''}${index+size<total?actionButton(prefix,t('下一页','Next'),index+size):''}</div>`
}
async function socialDetails(id, offset = 0) {
  const box = $('#discussion')
  if (!box) return
  const data = await post('comments', {
    key: id,
    offset
  })
  if (box !== $('#discussion') || page !== 'detail' || movieId !== id) return
  commentPage = offset
  const m = data.mine
  box.innerHTML = `<div class="socialRow"><h2>${t('观众短评','Reviews')} · ${data.count}</h2>${data.count?`<b>★ ${data.average} / 5</b>`:''}</div>
 ${user?`<form class="socialForm" data-op="comment" data-key="${id}">
 <div class="stars" role="group" aria-label="${t('我的评分','Your rating')}">${[1,2,3,4,5].map(i=>`<label><input type="radio" name="rating" value="${i}" ${m?.rating===i?'checked':''} required>${i} ★</label>`).join('')}</div>
 <textarea name="text" maxlength="1000" rows="3" required placeholder="${t('哪一幕让你印象最深？请标注剧透。','Which scene stayed with you? Mark spoilers.')}">${esc(m?.text||'')}</textarea>
 <div class="socialRow"><button class="primary">${m?t('更新短评','Update'):t('发布短评','Post review')}</button>
 ${m?actionButton('removeReview',t('删除我的短评','Delete my review'),m.id):''}<small>${m?.hidden?t('该短评已被管理员隐藏。','Hidden by a moderator.'):t('昵称、头像、短评与评分将公开，评分会影响推荐。','Your nickname, avatar, review and rating are public. Ratings inform recommendations.')}</small></div></form>`:actionButton('auth',t('登录后评分与评论','Sign in to review'),'login')}
 ${data.comments.map(c=>reviewRow(c)).join('')}${pageBtns('reviews',offset,30,data.count)}`
}
async function socialAdmin(offset = 0, result = null) {
  const box = $('#other')
  if (!viewer?.admin) {
    box.innerHTML = `<p>${t('此页面仅供管理员使用。','Administrator access required.')}</p>`;
    return
  }
  const data = result || await post('admin', {
    offset
  })
  if (page !== 'admin' || !viewer.admin) return
  adminPage = offset
  ui.study = data.study;
  ui.benchmark = data.benchmark
  box.innerHTML =
    `<h1>${t('管理中心','Admin center')}</h1>
 <div class="socialRow"><b>${data.users} ${t('位用户','users')}</b><b>${data.total} ${t('条短评','reviews')}</b><b>${data.hidden} ${t('条已隐藏','hidden')}</b></div>
 <p>${t('推荐统计更新于','Recommendations updated')} ${new Date(data.maintenance.updated*1000).toLocaleString()} ${data.maintenance.failed?t('更新失败，已保留上次结果。','Showing last successful update.'):''}</p>
 <details class="lab"><summary>${t('实验室 · 推荐对照','Lab · Experiments')}</summary><div id="labReport"></div></details>
 <h2>${t('评论审核','Moderation')}</h2>${data.comments.map(c=>reviewRow(c,true)).join('')}${pageBtns('adminPage',offset,50,data.total)}`
  lab()
}

document.addEventListener('submit', async e => {
  const form = e.target,
    op = form.dataset.op
  if (!op) return
  e.preventDefault()
  const body = Object.fromEntries(new FormData(form))
  const submit = form.querySelector('button:not([type="button"])')
  submit.disabled = true
  try {
    if (op === 'profile') body.consent = !!body.consent
    if (op === 'list_edit') body.id = Number(form.dataset.list)
    if (op === 'comment') {
      body.key = form.dataset.key
      body.rating = Number(body.rating)
      await post('comment', body)
      if (movieId === body.key && page === 'detail') await socialDetails(body.key)
      return
    }
    const result = await post(op, body)
    if (op === 'list_edit' || op === 'list_create') {
      viewer = result
      if (pendingListKey && op === 'list_create') {
        const id = viewer.lists.find(l => l.title === body.title.trim()).id
        viewer = await post('list_item', {
          id,
          key: pendingListKey,
          add: true
        })
        pendingListKey = ''
      }
      dialog.close()
      if (page === 'list') socialLibrary()
      toast(t('片单已保存', 'List saved'))
    } else {
      session(result)
      if (op === 'profile') toast(t('资料已更新', 'Profile saved'))
    }
  } catch (err) {
    showError(err)
  } finally {
    submit.disabled = false
  }
})
document.addEventListener('click', async e => {
  const b = e.target.closest('button[data-social]')
  if (!b) return
  const {
    social: op,
    value: v
  } = b.dataset
  const id = Number(v)
  b.disabled = true
  try {
    switch (op) {
      case 'auth':
        return authForm(v)
      case 'code': {
        const field = b.form.elements.email
        if (!field.reportValidity()) return
        const result = await post('code', {
          email: field.value,
          purpose: v
        })
        const until = Date.now() + result.retry * 1000
        if (!b.isConnected) return
        $('#codeStatus').textContent = viewer.auth.mail === 'console' ? t('请在启动终端查看验证码。',
          'See the local terminal.') : t('如邮箱符合条件，请在 10 分钟内查收并填写验证码。',
          'Check your inbox. The code expires in 10 minutes.')
        b.dataset.wait = '1'

        function tick() {
          if (!b.isConnected) return
          const left = Math.ceil((until - Date.now()) / 1000)
          b.textContent = left > 0 ? left + 's' : t('重新发送', 'Resend')
          if (left > 0) setTimeout(tick, 1000)
          else {
            delete b.dataset.wait;
            b.disabled = false
          }
        }
        tick();
        return
      }
      case 'logout':
        return session(await post('logout'))
      case 'lists':
        return navigate('list')
      case 'admin':
        return navigate('admin')
      case 'new':
        pendingListKey = v;
        return editList(null)
      case 'edit':
        pendingListKey = '';
        return editList(viewer.lists.find(l => l.id === id))
      case 'delete':
        return sheet(
          `<h2>${t('确认删除这份片单？','Delete this list?')}</h2><p>${esc(viewer.lists.find(l=>l.id===id).title)}</p>${actionButton('confirmDelete',t('确认删除','Delete'),id)} ${actionButton('list',t('取消','Cancel'),id)}`
          )
      case 'confirmDelete':
        viewer = await post('list_delete', {
          id
        });
        dialog.close();
        socialLibrary();
        return
      case 'toggle': {
        const key = $('#panel').dataset.work
        const add = !viewer.lists.find(l => l.id === id).items.includes(key)
        viewer = await post('list_item', {
          key,
          id,
          add
        })
        if (page === 'list') socialLibrary()
        return socialSave(key)
      }
      case 'remove': {
        const listId = Number($('#panel').dataset.list)
        viewer = await post('list_item', {
          key: v,
          id: listId,
          add: false
        })
        socialLibrary();
        return await openList(listId)
      }
      case 'list':
        return await openList(id)
      case 'removeReview':
        if (!confirm(t('确认删除自己的评分和短评？', 'Delete your review and rating?'))) return
        await post('comment_delete', {
          id,
          key: movieId
        })
        return await socialDetails(movieId)
      case 'reviews':
        return await socialDetails(movieId, id)
      case 'adminPage':
        return await socialAdmin(id)
      case 'hide':
      case 'unhide':
        return await socialAdmin(adminPage, await post('moderate', {
          id,
          hidden: op === 'hide',
          offset: adminPage
        }))
    }
  } catch (err) {
    showError(err)
  } finally {
    if (!b.dataset.wait) b.disabled = false
  }
})
