import { createFavorites } from './favorites.js';

(() => {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const filterControls = { q: $('search-input'), family: $('family-filter'), ext: $('ext-filter'), source: $('source-filter') };
  const sourceNames = { client: '客户端路径清单', archive: '本地导出压缩包', table: '数据表', reference: '文本引用' };
  const sourceTokens = new Map([['client', 'client'], ['game-files.zip', 'archive'], ['references', 'reference']]);
  const pageDefaults = { page: 1, inPage: 1, outPage: 1 };
  const keys = ['q', 'family', 'ext', 'source', 'page', 'path', 'inPage', 'outPage'];
  const formatter = new Intl.NumberFormat('zh-CN');
  const format = (value) => formatter.format(value);
  const mobile = window.matchMedia('(max-width: 800px)');
  const siteTitle = document.title;
  const requests = new Map();
  const list = { key: null, result: null, error: null };
  const detail = { key: null, result: null, path: '', error: null };
  let stats = null;
  let statsError = null;
  const changeState = { kind: '', page: 1, result: null };
  let toastTimer;
  let state = parseLocation();
  const favorites = createFavorites({ $, element, detailURL, toast, current: () => detail.result });

  function own(record, key) {
    return record && Object.hasOwn(record, key) ? record[key] : undefined;
  }

  function pageNumber(value) {
    if (typeof value === 'string' && !/^\d+$/.test(value)) return 1;
    const number = Number(value);
    return Number.isSafeInteger(number) && number > 0 ? number : 1;
  }

  function quantity(value, fallback = 0) {
    const number = Number(value);
    return Number.isFinite(number) && number >= 0 ? Math.floor(number) : fallback;
  }

  function parseLocation() {
    const query = new URLSearchParams(window.location.search);
    const parsed = {};
    for (const key of keys) parsed[key] = own(pageDefaults, key) ? pageNumber(query.get(key)) : query.get(key) || '';
    if (!own(sourceNames, parsed.source)) parsed.source = '';
    if (!parsed.path) parsed.inPage = parsed.outPage = 1;
    return parsed;
  }

  function params(value, names = keys) {
    const query = new URLSearchParams();
    for (const key of names) {
      if (value[key] && value[key] !== pageDefaults[key]) query.set(key, value[key]);
    }
    return query.toString();
  }

  function urlFor(value) {
    const query = params(value);
    return window.location.pathname + (query ? '?' + query : '');
  }

  function go(patch, focusTarget) {
    const next = { ...state, ...patch };
    if (!next.path) next.inPage = next.outPage = 1;
    const url = urlFor(next);
    if (url !== window.location.pathname + window.location.search) history.pushState(null, '', url);
    const previousPath = state.path;
    state = next;
    syncView();
    placeFocus(focusTarget, previousPath);
  }

  function canonicalPages(patch) {
    if (Object.entries(patch).every(([key, value]) => state[key] === value)) return;
    state = { ...state, ...patch };
    history.replaceState(null, '', urlFor(state) + window.location.hash);
    updateLinks();
  }

  function placeFocus(target, previousPath) {
    if (!target) return;
    if (target === 'list') {
      const row = [...$('results-content').querySelectorAll('.result-row')].find((item) => comparablePath(item.dataset.path) === comparablePath(previousPath));
      const dest = row || $('results-title');
      dest.focus({ preventScroll: true });
      dest.scrollIntoView({ block: row ? 'nearest' : 'start' });
      return;
    }
    const dest = $(target);
    dest.focus({ preventScroll: true });
    if ((target === 'detail-heading' && mobile.matches) || target === 'results-title') dest.scrollIntoView({ block: 'start' });
    else if (target === 'incoming-title' || target === 'outgoing-title') dest.scrollIntoView({ block: 'nearest' });
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = String(text);
    return node;
  }

  function strings(values) {
    return Array.isArray(values) ? values.filter((value) => typeof value === 'string' && value.trim()) : [];
  }

  function label(kind, value, empty = '未标注') {
    return own(stats?.labels?.[kind], value) || value || empty;
  }

  function extLabel(value) {
    return value ? (value.startsWith('.') ? value : `.${value}`) : '—';
  }

  function sourceLabel(raw) {
    const known = sourceTokens.get(raw);
    return known ? own(stats?.labels?.sources, known) || sourceNames[known] : `表：${raw}`;
  }

  function titleFor(item) {
    return item.title || String(item.path).split(/[\\/]/).filter(Boolean).pop() || '未命名资源';
  }

  function message(title, description, actions = []) {
    const box = element('div', 'state-message');
    box.append(element('strong', '', title));
    if (description) box.append(element('small', '', description));
    if (actions.length) {
      const items = element('ul');
      for (const [labelText, handler] of actions) {
        const item = element('li');
        const button = element('button', 'button button-outline', labelText);
        button.type = 'button';
        button.addEventListener('click', handler);
        item.append(button);
        items.append(item);
      }
      box.append(items);
    }
    return box;
  }

  function connection(tone, text) {
    $('connection').dataset.tone = tone;
    $('connection-label').textContent = text;
  }

  async function fetchJSON(scope, endpoint, accept, fail) {
    requests.get(scope)?.abort();
    const controller = new AbortController();
    requests.set(scope, controller);
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, 15000);
    try {
      const response = await fetch(endpoint, { signal: controller.signal, headers: { Accept: 'application/json' }, cache: 'no-store' });
      const body = await response.json().catch(() => null);
      if (controller.signal.aborted) {
        if (timedOut) throw new Error('本地服务没有及时响应，请重试。');
        return;
      }
      if (!response.ok) {
        const error = new Error(typeof body?.error === 'string' ? body.error : `本地服务返回错误（${response.status}）。`);
        error.status = response.status;
        throw error;
      }
      if (!body || typeof body !== 'object') throw new Error('本地服务返回了无法读取的数据。');
      if (requests.get(scope) === controller) accept(body);
    } catch (error) {
      if (requests.get(scope) === controller && (!controller.signal.aborted || timedOut)) {
        const userError = timedOut ? new Error('本地服务没有及时响应，请重试。')
          : error instanceof TypeError ? new Error('无法连接本地服务，请检查服务是否已启动。') : error;
        fail(userError);
      }
    } finally {
      clearTimeout(timer);
      if (requests.get(scope) === controller) requests.delete(scope);
    }
  }

  function loadStats() {
    connection('pending', '正在读取索引');
    fetchJSON('stats', '/api/stats', (payload) => {
      stats = payload;
      statsError = null;
      connection('ok', '本地索引就绪');
      $('stat-total').textContent = format(quantity(stats.total));
      $('stat-links').textContent = format(quantity(stats.links));
      $('stat-client').textContent = format(quantity(stats.client));
      const tables = Array.isArray(stats.sourceTables) ? stats.sourceTables.length
        : stats.sourceTables && typeof stats.sourceTables === 'object' ? Object.keys(stats.sourceTables).length : quantity(stats.sourceTables);
      const localSources = [stats.hasList ? '客户端清单' : '', stats.hasArchive ? '本地压缩包' : '', tables ? `${format(tables)} 张数据表` : ''].filter(Boolean);
      $('footer-sources').textContent = localSources.length ? `本地来源：${localSources.join(' · ')}` : '本地读取 · 不联网获取素材';
      if (stats.built) $('footer-sources').title = `索引生成时间：${stats.built}`;
      const changeButton = $('open-changes');
      changeButton.hidden = !stats.hasBaseline;
      if (stats.hasBaseline) changeButton.textContent = `本次变化 · +${format(quantity(stats.changeAdded))} / −${format(quantity(stats.changeRemoved))}`;
      refillFilters();
      if (list.result && !list.error) renderList(list.result, false);
      if (detail.result && !detail.error) renderDetailLabels(detail.result);
    }, (error) => {
      statsError = error;
      connection('error', error.status === 503 ? '索引未就绪' : '索引状态读取失败');
      $('footer-sources').textContent = '未能读取本地索引状态';
    });
  }

  function filterOption(value, text) {
    const option = element('option', '', text);
    option.value = value;
    return option;
  }

  function refillFilters() {
    for (const [key, counts, kind, prompt] of [
      ['family', stats?.families, 'families', '全部分类'],
      ['ext', stats?.types, 'types', '全部扩展名'],
    ]) {
      const select = filterControls[key];
      const entries = Object.entries(counts || {}).filter(([value]) => value);
      entries.sort((a, b) => quantity(b[1]) - quantity(a[1]) || a[0].localeCompare(b[0]));
      const options = entries.map(([value, count]) => {
        const text = key === 'ext' ? `${extLabel(value)}${own(stats?.labels?.types, value) ? ' · ' + label(kind, value) : ''}` : label(kind, value);
        return filterOption(value, `${text} (${format(quantity(count))})`);
      });
      select.replaceChildren(filterOption('', prompt), ...options);
    }
    const source = filterControls.source;
    for (const name of Object.keys(sourceNames)) {
      const opt = [...source.options].find((item) => item.value === name);
      if (opt) opt.textContent = own(stats?.labels?.sources, name) || sourceNames[name];
    }
    syncSelects();
  }

  function syncSelects() {
    for (const key of ['family', 'ext', 'source']) {
      const select = filterControls[key];
      const requested = state[key];
      for (const option of [...select.options]) if (option.dataset.temporary && option.value !== requested) option.remove();
      if (requested && ![...select.options].some((item) => item.value === requested)) {
        const option = filterOption(requested, key === 'ext' ? extLabel(requested) : label('families', requested));
        option.dataset.temporary = 'true';
        select.append(option);
      }
      select.value = requested;
    }
  }

  function detailURL(path) {
    return urlFor({ ...state, path, inPage: 1, outPage: 1 });
  }

  function comparablePath(path) {
    return path.replaceAll('\\', '/').toLowerCase();
  }

  function searchLink(text, query, hint) {
    const link = element('a', 'badge search-link', text);
    link.href = urlFor({ q: query });
    link.dataset.search = query;
    link.title = hint || `搜索：${query}`;
    return link;
  }

  function renderDirectories(path) {
    const folders = path.split('/').slice(0, -1);
    const nav = $('directories');
    nav.replaceChildren(element('span', '', '查目录'));
    let prefix = '';
    for (const folder of folders) {
      prefix += folder + '/';
      nav.append(searchLink(folder + '/', prefix, `查看此目录及子目录：${prefix}`));
    }
  }

  function updateLinks() {
    for (const link of document.querySelectorAll('a[data-path]')) {
      link.href = detailURL(link.dataset.path);
      if (link.classList.contains('result-row')) {
        const current = Boolean(state.path) && comparablePath(link.dataset.path) === comparablePath(detail.result?.path || state.path);
        if (current) link.setAttribute('aria-current', 'true');
        else link.removeAttribute('aria-current');
      }
    }
  }

  function resultRow(item, number) {
    const row = element('a', 'result-row');
    row.dataset.path = item.path;
    row.classList.toggle('is-saved', favorites.has(item.path));
    const title = titleFor(item);
    const info = element('div', 'result-main');
    const id = element('div', 'result-path', item.path);
    id.title = item.path;
    info.append(element('div', 'result-title', title), id);
    const parts = strings(item.sources);
    if (parts.length) {
      const sources = element('div', 'result-sources');
      for (const part of parts.slice(0, 3)) sources.append(element('span', 'badge', sourceLabel(part)));
      if (parts.length > 3) sources.append(element('span', 'badge', `+${parts.length - 3}`));
      info.append(sources);
    }
    const ext = element('span', 'result-ext', extLabel(item.ext));
    ext.title = label('types', item.ext, '无扩展名');
    row.append(element('span', 'result-number', String(number).padStart(2, '0')), info, ext);
    return row;
  }

  function pages(payload) {
    return Math.max(1, Math.ceil(quantity(payload.total) / Math.max(1, quantity(payload.pageSize, 30))));
  }

  function renderList(payload, announce = true) {
    const total = quantity(payload.total);
    const page = pageNumber(payload.page);
    const items = Array.isArray(payload.items) ? payload.items.filter((item) => typeof item?.path === 'string') : [];
    const offset = (page - 1) * Math.max(1, quantity(payload.pageSize, 30));
    const result = $('results-content');
    const focusedPath = result.contains(document.activeElement) ? document.activeElement?.dataset?.path : null;
    $('list-heading').hidden = !items.length;
    $('list-pager').hidden = !items.length || pages(payload) === 1;
    $('results-count').textContent = `${format(total)} 条路径`;
    if (!items.length) {
      const filtered = Boolean(state.q || state.family || state.ext || state.source);
      result.replaceChildren(filtered
        ? message('没有找到匹配的路径', '试试更短的关键词，或减少筛选条件。', [['清除筛选', resetSearch]])
        : message('索引里没有路径', '如刚生成索引，请重新读取。', [['重新读取', retryList]]));
    } else {
      const fragment = document.createDocumentFragment();
      items.forEach((item, index) => fragment.append(resultRow(item, offset + index + 1)));
      result.replaceChildren(fragment);
      $('list-position').textContent = `${format(offset + 1)}–${format(offset + items.length)} / ${format(total)}`;
      $('page-input').value = page;
      $('page-maximum').textContent = format(pages(payload));
      $('list-prev').disabled = page <= 1;
      $('list-next').disabled = page >= pages(payload);
    }
    updateLinks();
    if (focusedPath) [...result.children].find((row) => row.dataset.path === focusedPath)?.focus({ preventScroll: true });
    if (announce) $('list-announcement').textContent = total ? `找到 ${format(total)} 条路径，第 ${page} 页。` : '没有找到匹配的路径。';
  }

  function queryList() {
    const key = params(state, ['q', 'family', 'ext', 'source', 'page']);
    if (list.key === key) return;
    list.key = key;
    list.result = null;
    list.error = null;
    $('results-content').setAttribute('aria-busy', 'true');
    $('results-content').replaceChildren(message('正在搜索索引…'));
    $('results-count').textContent = '正在读取';
    $('list-heading').hidden = true;
    $('list-pager').hidden = true;
    fetchJSON('list', `/api/search${key ? '?' + key : ''}`, (payload) => {
      if (!Array.isArray(payload.items)) throw new Error('本地服务没有返回路径列表。');
      list.result = payload;
      canonicalPages({ page: pageNumber(payload.page) });
      list.key = params(state, ['q', 'family', 'ext', 'source', 'page']);
      renderList(payload);
      $('results-content').setAttribute('aria-busy', 'false');
    }, (error) => {
      list.error = error;
      const title = error.status === 503 ? '本地索引未就绪' : '无法读取路径列表';
      $('results-count').textContent = '—';
      $('results-content').replaceChildren(message(title, error.message, [['重试', retryList]]));
      $('results-content').setAttribute('aria-busy', 'false');
      $('list-announcement').textContent = `${title}。${error.message}`;
    });
  }

  function retryList() {
    $('results-title').focus({ preventScroll: true });
    if (statsError || !stats) loadStats();
    list.key = null;
    queryList();
  }

  function chips(container, values, toLabel = (value) => value, style = '', queryFor = null) {
    container.replaceChildren();
    container.classList.toggle('chips', values.length > 0 && container.tagName === 'DD');
    if (!values.length && container.tagName === 'DD') container.textContent = '未标注';
    for (const value of values) {
      const query = queryFor?.(value);
      container.append(query ? searchLink(toLabel(value), query) : element('span', `badge ${style}`.trim(), toLabel(value)));
    }
  }

  function renderDetailLabels(payload) {
    const family = label('families', payload.family);
    const ext = extLabel(payload.ext);
    const extName = own(stats?.labels?.types, payload.ext);
    chips($('detail-badges'), [payload.indexed === false ? '未单独收录' : '索引条目'], undefined, 'badge-accent');
    $('effect-family').textContent = family;
    $('effect-ext').textContent = extName && extName !== ext ? `${ext} · ${extName}` : ext;
    chips($('effect-sources'), strings(payload.sources), sourceLabel, '',
      (source) => sourceTokens.has(source) ? null : `${source}[*]`);
  }

  function renderRelation(kind, payload) {
    const total = quantity(payload.total);
    const items = Array.isArray(payload.items) ? payload.items.filter((item) => typeof item?.path === 'string') : [];
    const page = pageNumber(payload.page);
    const maxPage = pages(payload);
    const listNode = $(`${kind}-list`);
    $(`${kind}-count`).textContent = `${format(total)} 条`;
    $(`${kind}-pager`).hidden = maxPage === 1;
    $(`${kind}-prev`).disabled = page <= 1;
    $(`${kind}-next`).disabled = page >= maxPage;
    $(`${kind}-page`).textContent = `${format(page)} / ${format(maxPage)}`;
    const frag = document.createDocumentFragment();
    for (const item of items) {
      const row = element('div', 'relation-item');
      const link = element('a', 'relation-link');
      link.dataset.path = item.path;
      link.title = item.path;
      const title = titleFor(item);
      if (item.title && title !== item.path) link.append(element('strong', '', title));
      link.append(element('span', 'relation-path', item.path));
      row.append(link);
      if (item.indexed === false) row.append(element('span', 'relation-unindexed', '仅引用'));
      frag.append(row);
    }
    if (!items.length) frag.append(element('span', 'relation-empty', kind === 'incoming' ? '暂无被引用记录。' : '暂无引用记录。'));
    listNode.replaceChildren(frag);
  }

  function localPreviewURL(raw) {
    if (typeof raw !== 'string' || !raw.trim()) return null;
    try {
      const url = new URL(raw, window.location.origin);
      return url.origin === window.location.origin && /^(http:|https:)$/.test(url.protocol) && !url.username && !url.password ? url.href : null;
    } catch {
      return null;
    }
  }

  function renderPreview(payload) {
    const area = $('preview');
    area.replaceChildren(element('h3', '', '本地静态图'));
    if (payload.relatedWork) {
      const link = element('a', 'work-candidate', '候选原创作品 · ' + payload.relatedWork.title + ' ↗');
      link.href = '/gallery?work=' + encodeURIComponent(payload.relatedWork.id);
      area.append(link);
    }
    const url = localPreviewURL(payload.preview);
    if (!url) {
      area.append(element('p', '', '这个条目没有配置本地静态图。'));
      return;
    }
    const figure = element('figure');
    const img = element('img');
    img.alt = `本地静态图：${titleFor(payload)}`;
    img.loading = 'lazy';
    img.decoding = 'async';
    img.referrerPolicy = 'no-referrer';
    img.addEventListener('error', () => { if (area.contains(figure)) figure.replaceWith(element('p', '', '无法加载配置的本地静态图。')); }, { once: true });
    img.src = url;
    const caption = payload.previewSource === 'simulation' ? '本机仿真参考帧 · 仅用于核对，效果和阶段待确认。' : '用户提供的本地静态图，不是特效播放。';
    figure.append(img, element('figcaption', '', caption));
    area.append(figure);
  }

  function renderDetail(payload, retained = null) {
    $('detail-status').hidden = true;
    $('detail-content').hidden = false;
    $('detail-content').setAttribute('aria-busy', 'false');
    if (!retained) {
      const title = titleFor(payload);
      $('effect-title').textContent = title;
      $('effect-path').textContent = payload.path;
      $('effect-path').title = payload.path;
      renderDirectories(payload.path);
      $('unindexed-note').hidden = payload.indexed !== false;
      const aliases = strings(payload.aliases);
      const refs = strings(payload.refs);
      $('alias-row').hidden = !aliases.length;
      $('refs-row').hidden = !refs.length;
      chips($('effect-aliases'), aliases);
      chips($('effect-refs'), refs, undefined, '', (ref) => ref);
      renderDetailLabels(payload);
      renderPreview(payload);
      document.title = `${title} · ${siteTitle}`;
    }
    for (const kind of ['incoming', 'outgoing']) {
      if (!retained || payload[kind].page !== retained[kind]?.page || payload[kind].total !== retained[kind]?.total) renderRelation(kind, payload[kind]);
    }
    updateLinks();
    $('detail-announcement').textContent = retained
      ? `已更新引用：被引用第 ${pageNumber(payload.incoming.page)} 页，引用第 ${pageNumber(payload.outgoing.page)} 页。`
      : `已打开资源：${titleFor(payload)}。`;
  }

  function queryDetail() {
    if (!state.path) {
      if (detail.key === null && $('detail-status').firstChild) return;
      requests.get('detail')?.abort();
      requests.delete('detail');
      Object.assign(detail, { key: null, result: null, path: '', error: null });
      document.title = siteTitle;
      $('detail-content').hidden = true;
      $('detail-content').setAttribute('aria-busy', 'false');
      $('detail-status').hidden = false;
      $('detail-status').replaceChildren(message('尚未选择资源', '从路径列表选择一条记录，查看来源与引用关系。'));
      $('detail-announcement').textContent = '';
      return;
    }
    const key = params(state, ['path', 'inPage', 'outPage']);
    if (detail.key === key) return;
    const retained = detail.path === state.path && !detail.error ? detail.result : null;
    Object.assign(detail, { key, path: state.path, result: retained, error: null });
    $('detail-content').setAttribute('aria-busy', 'true');
    if (!retained) {
      document.title = siteTitle;
      $('detail-content').hidden = true;
      $('detail-status').hidden = false;
      $('detail-status').replaceChildren(message('正在读取资源详情…'));
      $('detail-panel').scrollTop = 0;
    }
    for (const kind of ['incoming', 'outgoing']) {
      $(`${kind}-prev`).disabled = true;
      $(`${kind}-next`).disabled = true;
    }
    fetchJSON('detail', `/api/effect?${key}`, (payload) => {
      if (typeof payload.path !== 'string' || !payload.incoming || !payload.outgoing) throw new Error('本地服务没有返回完整的资源详情。');
      detail.result = payload;
      favorites.checked(payload.path, true);
      canonicalPages({ inPage: pageNumber(payload.incoming.page), outPage: pageNumber(payload.outgoing.page) });
      detail.key = params(state, ['path', 'inPage', 'outPage']);
      renderDetail(payload, retained);
      for (const kind of ['incoming', 'outgoing']) {
        $(`${kind}-prev`).disabled = pageNumber(payload[kind].page) <= 1;
        $(`${kind}-next`).disabled = pageNumber(payload[kind].page) >= pages(payload[kind]);
      }
    }, (error) => {
      detail.error = error;
      if (error.status === 404) favorites.checked(comparablePath(state.path), false);
      const title = error.status === 503 ? '本地索引未就绪' : error.status === 404 ? '未找到这个资源路径' : '无法读取资源详情';
      $('detail-content').hidden = true;
      $('detail-content').setAttribute('aria-busy', 'false');
      $('detail-status').hidden = false;
      const reason = error.status === 404 ? `${error.message} ${state.path}` : error.message;
      $('detail-status').replaceChildren(message(title, reason, [['重试', retryDetail], ['返回列表', closeDetail]]));
      $('detail-announcement').textContent = `${title}。${error.message}`;
    });
  }

  function retryDetail() {
    $('detail-heading').focus({ preventScroll: true });
    if (statsError || !stats) loadStats();
    detail.key = null;
    queryDetail();
  }

  function loadChanges() {
    const query = new URLSearchParams({ page: String(changeState.page) });
    if (changeState.kind) query.set('kind', changeState.kind);
    const listNode = $('change-list');
    listNode.setAttribute('aria-busy', 'true');
    listNode.replaceChildren(element('p', 'change-empty', '正在读取本次索引变化…'));
    fetchJSON('changes', `/api/changes?${query}`, (payload) => {
      const items = Array.isArray(payload.items) ? payload.items : [];
      changeState.result = payload;
      const maxPage = pages(payload);
      $('changes-page').textContent = `${format(pageNumber(payload.page))} / ${format(maxPage)}`;
      $('changes-prev').disabled = pageNumber(payload.page) <= 1;
      $('changes-next').disabled = pageNumber(payload.page) >= maxPage;
      $('changes-note').textContent = `最近一次重建：新增 ${format(quantity(payload.added))} 条，移除 ${format(quantity(payload.removed))} 条。这里只表示路径清单差异，不代表效果已确认。`;
      if (!items.length) {
        listNode.replaceChildren(element('p', 'change-empty', payload.hasBaseline ? '最近一次重建没有路径变化。' : '没有可比较的上次成功索引。'));
      } else {
        const fragment = document.createDocumentFragment();
        for (const item of items) {
          const row = element('div', 'change-item');
          const kind = element('span', 'change-kind', item.kind === 'added' ? '新增' : '移除');
          kind.dataset.kind = item.kind;
          const labelText = `${item.title || titleFor(item)} · ${item.path}`;
          if (item.kind === 'added') {
            const link = element('a', '', labelText);
            link.dataset.path = item.path;
            link.href = detailURL(item.path);
            row.append(kind, link);
          } else {
            const path = element('code', '', labelText);
            row.append(kind, path);
          }
          fragment.append(row);
        }
        listNode.replaceChildren(fragment);
      }
      listNode.setAttribute('aria-busy', 'false');
    }, (error) => {
      changeState.result = null;
      $('changes-note').textContent = error.message;
      $('changes-page').textContent = '—';
      $('changes-prev').disabled = true;
      $('changes-next').disabled = true;
      listNode.replaceChildren(element('p', 'change-empty', '无法读取索引变化，请关闭后重试。'));
      listNode.setAttribute('aria-busy', 'false');
    });
  }

  function turnChanges(delta) {
    if (!changeState.result) return;
    const maxPage = pages(changeState.result);
    const next = Math.max(1, Math.min(maxPage, changeState.page + delta));
    if (next === changeState.page) return;
    changeState.page = next;
    loadChanges();
  }

  function syncView() {
    filterControls.q.value = state.q;
    syncSelects();
    $('workspace').dataset.selection = state.path ? 'active' : 'none';
    $('close-detail').hidden = !state.path;
    queryList();
    queryDetail();
    updateLinks();
  }

  function resetSearch() {
    go({ q: '', family: '', ext: '', source: '', page: 1, path: '' });
    filterControls.q.focus();
  }

  function submitSearch() {
    const filters = Object.fromEntries(Object.entries(filterControls).map(([field, input]) => [field, input.value.trim()]));
    go({ ...filters, page: 1, path: '' });
    if (list.error && !requests.has('list')) retryList();
  }

  function closeDetail() {
    go({ path: '' }, 'list');
  }

  function turnPage(target) {
    if (!list.result) return;
    const page = Math.max(1, Math.min(pages(list.result), target));
    if (page !== state.page) go({ page }, 'results-title');
    else $('page-input').value = state.page;
  }

  function turnRelation(kind, delta) {
    const part = detail.result?.[kind];
    if (!part) return;
    const page = Math.max(1, Math.min(pages(part), pageNumber(part.page) + delta));
    if (page !== part.page) go({ [kind === 'incoming' ? 'inPage' : 'outPage']: page }, `${kind}-title`);
  }

  function toast(text) {
    clearTimeout(toastTimer);
    $('toast').textContent = text;
    $('toast').classList.add('is-visible');
    toastTimer = setTimeout(() => {
      $('toast').classList.remove('is-visible');
      $('toast').textContent = '';
    }, 2200);
  }

  async function copyPath() {
    const path = detail.result?.path;
    if (!path) return;
    try {
      if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
      await navigator.clipboard.writeText(path);
      if (detail.result?.path === path) toast('已复制资源路径');
    } catch {
      if (detail.result?.path !== path) return;
      const selection = window.getSelection();
      if (selection) {
        const range = document.createRange();
        range.selectNodeContents($('effect-path'));
        selection.removeAllRanges();
        selection.addRange(range);
      }
      toast('无法自动复制；已选中路径，可手动复制。');
    }
  }

  $('search-form').addEventListener('submit', (event) => {
    event.preventDefault();
    submitSearch();
  });
  for (const key of ['family', 'ext', 'source']) filterControls[key].addEventListener('change', submitSearch);
  $('reset-filters').addEventListener('click', resetSearch);
  $('close-detail').addEventListener('click', closeDetail);
  $('open-changes').addEventListener('click', () => {
    $('changes').showModal();
    changeState.page = 1;
    loadChanges();
  });
  $('close-changes').addEventListener('click', () => $('changes').close());
  $('changes-prev').addEventListener('click', () => turnChanges(-1));
  $('changes-next').addEventListener('click', () => turnChanges(1));
  for (const button of document.querySelectorAll('[data-change-kind]')) {
    button.addEventListener('click', () => {
      changeState.kind = button.dataset.changeKind;
      changeState.page = 1;
      for (const option of document.querySelectorAll('[data-change-kind]')) option.setAttribute('aria-pressed', String(option === button));
      loadChanges();
    });
  }
  $('copy-path').addEventListener('click', copyPath);
  $('list-prev').addEventListener('click', () => turnPage(state.page - 1));
  $('list-next').addEventListener('click', () => turnPage(state.page + 1));
  $('page-input').addEventListener('keydown', (event) => {
    if (event.key !== 'Enter' || event.isComposing) return;
    event.preventDefault();
    const text = event.currentTarget.value.trim();
    const value = Number(text);
    if (/^\d+$/.test(text) && Number.isSafeInteger(value) && value >= 1) turnPage(value);
    else {
      event.currentTarget.value = state.page;
      toast('请输入有效的正整数页码。');
    }
  });
  $('page-input').addEventListener('blur', (event) => { event.currentTarget.value = state.page; });
  for (const kind of ['incoming', 'outgoing']) {
    $(`${kind}-prev`).addEventListener('click', () => turnRelation(kind, -1));
    $(`${kind}-next`).addEventListener('click', () => turnRelation(kind, 1));
  }

  $('search-examples').append(element('span', '', '试试'),
    searchLink('火球', '火球'), searchLink('光束表', 'MiscBeams[*]'),
    searchLink('投射物表', 'Projectiles[*]'), searchLink('地面效果表', 'GroundEffects[*]'));

  document.addEventListener('click', (event) => {
    const link = event.target instanceof Element ? event.target.closest('a[data-path], a[data-search]') : null;
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return;
    event.preventDefault();
    if ($('favorites').open) $('favorites').close();
    if ($('changes').open) $('changes').close();
    if (link.dataset.search) {
      go({ q: link.dataset.search, family: '', ext: '', source: '', page: 1, path: '' }, 'results-title');
    } else {
      if (detail.error && state.path === link.dataset.path) detail.key = null;
      go({ path: link.dataset.path, inPage: 1, outPage: 1 }, 'detail-heading');
    }
  });

  window.addEventListener('popstate', () => {
    const previousPath = state.path;
    const focusWasInWorkspace = $('workspace').contains(document.activeElement);
    state = parseLocation();
    syncView();
    if (focusWasInWorkspace) {
      if (state.path !== previousPath) {
        if (state.path && (mobile.matches || !$('workspace').contains(document.activeElement))) $('detail-heading').focus({ preventScroll: true });
        else if (!state.path && !$('results-content').contains(document.activeElement)) {
          const row = [...$('results-content').children].find((item) => item.dataset.path && comparablePath(item.dataset.path) === comparablePath(previousPath));
          (row || $('results-title')).focus({ preventScroll: true });
        }
      } else if (!$('workspace').contains(document.activeElement)) $('results-title').focus({ preventScroll: true });
    }
  });

  document.addEventListener('keydown', (event) => {
    if ($('favorites').open) return;
    if (event.defaultPrevented || event.isComposing || event.ctrlKey || event.altKey || event.metaKey) return;
    if (event.target instanceof Element && (event.target.matches('input, textarea, select') || event.target.isContentEditable)) return;
    if (event.key === '/') {
      event.preventDefault();
      filterControls.q.focus();
    } else if (event.key === 'Escape' && state.path && $('detail-panel').contains(document.activeElement)) {
      event.preventDefault();
      closeDetail();
    }
  });

  syncView();
  loadStats();
  if (state.path && mobile.matches && !window.location.hash) {
    requestAnimationFrame(() => $('detail-panel').scrollIntoView({ block: 'start' }));
  }
})();
if (window.location.pathname === '/catalog') document.getElementById('gallery-return').hidden = false;
