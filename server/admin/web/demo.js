// Demo shortcut: approve a parsed document straight into the app.
(function () {
  const approve = document.querySelector('#demo-publish');
  const remove = document.querySelector('#demo-remove');
  const state = document.querySelector('#demo-state');
  if (!approve) return;

  // Keep the one-click button in the bar that stays on screen. The full QA
  // controls of that bar come back when the full-process section is opened.
  const bar = document.querySelector('.preparation-bar');
  const full = document.querySelector('#demo-full');
  if (bar && full) {
    const originals = [...bar.children];
    const sync = () => originals.forEach((node) => { node.style.display = full.open ? '' : 'none'; });
    bar.append(document.querySelector('.demo-actions'));
    full.addEventListener('toggle', sync);
    sync();
  }

  function show(published) {
    activeJob.demo_published = published;
    document.querySelector('#detail-status').replaceWith(Object.assign(badge(activeJob.trang_thai, published), { id: 'detail-status' }));
    approve.textContent = published ? 'Cập nhật lại vào app' : 'Duyệt và đưa vào app';
    remove.hidden = !published;
    state.textContent = published ? '✓ Tài liệu này đang dùng trong phần hỏi đáp của app.' : '';
  }

  const original = window.syncPageView;
  window.syncPageView = function (job) {
    original?.(job);
    approve.disabled = !job.ket_qua;
    show(Boolean(job.demo_published));
  };

  async function run(button, path, done) {
    const id = activeJob.ma_tac_vu;
    button.disabled = true;
    state.textContent = 'Đang xử lý…';
    try {
      const result = await post('/jobs/' + id + path, {});
      done(result);
    } catch (error) {
      state.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  approve.addEventListener('click', () => run(approve, '/demo-publish', (result) => {
    show(true);
    state.textContent = '✓ Đã đưa ' + result.chunks + ' đoạn vào app. Hỏi ngay được.';
  }));
  remove.addEventListener('click', () => run(remove, '/demo-remove', () => {
    show(false);
    state.textContent = 'Đã gỡ tài liệu khỏi app.';
  }));
})();
