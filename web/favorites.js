const KEY = 'localexile.catalog.favorites.v1';
const LIMIT = 1500;
const MAX_BYTES = 4 * 1024 * 1024;

function decode(text) {
  const data = JSON.parse(text);
  if (data?.version !== 1 || !Array.isArray(data.items) || data.items.length > LIMIT) throw new Error('Invalid list');
  const items = new Map();
  for (const item of data.items) {
    if (typeof item?.path !== 'string' || typeof item.title !== 'string' || item.title.length > 256) throw new Error('Invalid item');
    const path = item.path.trim().replace(/[\\/]+/g, '/').toLowerCase();
    if (!path.startsWith('metadata/') || path.length > 512 || /[\u0000-\u001f\u007f<>:"|?*]/.test(path)
        || path.split('/').some(part => !part || part === '.' || part === '..')) throw new Error('Invalid path');
    if (!items.has(path)) items.set(path, item.title.trim() || path.split('/').pop());
  }
  return items;
}

function encode(items) {
  return JSON.stringify({ version: 1, items: Array.from(items, ([path, title]) => ({ path, title })) });
}

export function createFavorites({ $, element, detailURL, toast, current }) {
  const dialog = $('favorites');
  const filter = $('favorite-filter');
  const toggle = $('toggle-favorite');
  const note = $('favorites-note');
  const missing = new Set();
  let saved = new Map();
  let storageError = '';

  function load() {
    try {
      const raw = localStorage.getItem(KEY);
      saved = raw === null ? new Map() : decode(raw);
      storageError = '';
    } catch {
      storageError = '无法读取收藏，已暂停写入。请检查浏览器存储权限和本地数据。';
    }
  }

  function renderList(status = '') {
    const query = filter.value.trim().toLowerCase().replaceAll('\\', '/');
    const fragment = document.createDocumentFragment();
    let count = 0;
    for (const [path, title] of [...saved].reverse()) {
      if (!path.includes(query) && !title.toLowerCase().includes(query)) continue;
      const row = element('div', 'favorite-item');
      const link = element('a', '', title);
      link.dataset.path = path;
      link.href = detailURL(path);
      link.append(element('code', '', path));
      if (missing.has(path)) link.append(element('small', '', '当前索引未找到 · 点击复查'));
      const remove = element('button', 'button button-outline', '移除');
      remove.type = 'button';
      remove.setAttribute('aria-label', `移除收藏：${title}`);
      remove.addEventListener('click', () => {
        if (change(next => next.delete(path))) filter.focus();
      });
      row.append(link, remove);
      fragment.append(row);
      count++;
    }
    $('favorite-list').replaceChildren(fragment);
    const summary = !saved.size ? '还没有收藏。在资源详情点击「☆ 收藏」。'
      : count ? `显示 ${count} / ${saved.size} 条 · 仅保存在此浏览器` : '没有匹配的收藏。';
    note.textContent = storageError || status || summary;
    $('export-favorites').disabled = !saved.size;
    $('import-favorites').disabled = Boolean(storageError);
  }

  function refresh(status) {
    $('favorite-count').textContent = storageError ? '—' : saved.size;
    const active = saved.has(current()?.path);
    toggle.setAttribute('aria-pressed', String(active));
    toggle.textContent = active ? '★ 已收藏' : '☆ 收藏';
    for (const row of document.querySelectorAll('.result-row')) {
      row.classList.toggle('is-saved', saved.has(row.dataset.path));
    }
    if (dialog.open) renderList(status);
  }

  function change(edit) {
    load();
    const next = new Map(saved);
    edit(next);
    const raw = encode(next);
    let error = storageError;
    if (next.size > LIMIT || new Blob([raw]).size > MAX_BYTES) error = `收藏超出上限（${LIMIT} 条或 4 MiB），未写入。`;
    if (!error) {
      try {
        localStorage.setItem(KEY, raw);
        saved = next;
      } catch {
        error = '收藏未保存，请检查浏览器存储权限和剩余空间。';
      }
    }
    refresh(error);
    if (error && !dialog.open) toast(error);
    return !error;
  }

  toggle.addEventListener('click', () => {
    const item = current();
    if (!item) return;
    const remove = saved.has(item.path);
    if (change(next => remove ? next.delete(item.path) : next.set(item.path, item.title.slice(0, 256)))) {
      toast(remove ? '已取消收藏' : '已加入我的收藏');
    }
  });
  $('open-favorites').addEventListener('click', () => {
    load();
    filter.value = '';
    dialog.showModal();
    refresh();
  });
  $('close-favorites').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => $('favorite-list').replaceChildren());
  filter.addEventListener('input', () => renderList());
  $('export-favorites').addEventListener('click', () => {
    const url = URL.createObjectURL(new Blob([encode(saved)], { type: 'application/json' }));
    const link = element('a');
    link.href = url;
    link.download = 'localexile-favorites.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  $('import-favorites').addEventListener('click', () => $('favorites-file').click());
  $('favorites-file').addEventListener('change', async event => {
    const file = event.target.files[0];
    if (!file) return;
    event.target.value = '';
    if (file.size > MAX_BYTES) {
      note.textContent = '文件超过 4 MiB，未导入。';
      return;
    }
    let imported;
    try {
      imported = decode(await file.text());
    } catch {
      note.textContent = '收藏文件格式无效，未导入。请选择从特效库导出的 JSON。';
      return;
    }
    let added = 0;
    if (change(next => {
      for (const [path, title] of imported) {
        if (next.has(path)) continue;
        next.set(path, title);
        added++;
      }
    })) {
      filter.value = '';
      renderList(`新增 ${added} 条，收藏共 ${saved.size} 条。重复路径已合并。`);
    }
  });
  window.addEventListener('storage', event => {
    if (event.key !== KEY && event.key !== null) return;
    load();
    refresh();
  });
  load();
  refresh();
  return {
    has: path => saved.has(path),
    checked(path, found) {
      if (found) missing.delete(path);
      else if (saved.has(path)) missing.add(path);
      refresh();
    },
  };
}
