/* 对标视频 · 爆点与逆向提示词｜前端只渲染，抓取与分析都在后端。
   服务版读 /api/dataset；离线快照版读内嵌 window.__DATA__。 */
(() => {
  'use strict';

  const STATIC = !!window.__DATA__;
  const MP = window.__MEDIA__ || '/media/';
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (n) => n == null ? '—' : (n >= 10000 ? (n / 10000).toFixed(1) + '万' : String(n));
  const tierOf = (d) => d <= 11 ? 10 : (d <= 13.5 ? 12 : 15);

  let DATA = null;
  let MODE = 'strict';
  const promptOf = (v) => {
    const a = v.analysis || {};
    return MODE === 'strict'
      ? (a.seedance_prompt_strict || a.seedance_prompt || a.prompt_short || '')
      : (a.seedance_prompt || a.prompt_short || '');
  };

  async function copyText(text, btn) {
    try { await navigator.clipboard.writeText(text); }
    catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); } catch (_) {}
      ta.remove();
    }
    if (btn) {
      const old = btn.textContent;
      btn.textContent = '已复制 ✓';
      setTimeout(() => { btn.textContent = old; }, 1400);
    }
  }

  function downloadText(name, text) {
    const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url; a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function fillAccounts() {
    const sel = $('#fAccount');
    if (!sel) return;
    const counts = {};
    (DATA.videos || []).forEach(v => { const a = v.account || '未分组'; counts[a] = (counts[a] || 0) + 1; });
    const names = Object.keys(counts).sort((a, b) => counts[b] - counts[a]);
    sel.innerHTML = '<option value="">全部账号</option>' + names.map(n => `<option value="${esc(n)}">${esc(n)}（${counts[n]}）</option>`).join('');
  }

  function filtered() {
    const q = $('#q').value.trim().toLowerCase();
    const tier = $('#fTier').value, sort = $('#fSort').value;
    const acct = $('#fAccount') ? $('#fAccount').value : '';
    let out = (DATA.videos || []).filter(v => {
      const a = v.analysis || {};
      if (q && !(v.clean_title + ' ' + (a.content || '') + ' ' + (a.hook_short || '') + ' ' + (a.scene || '')).toLowerCase().includes(q)) return false;
      if (acct && (v.account || '未分组') !== acct) return false;
      if (tier && tierOf(v.duration || 0) !== Number(tier)) return false;
      return true;
    });
    if (sort === 'views') out.sort((a, b) => (b.view_count || 0) - (a.view_count || 0));
    if (sort === 'heat') out.sort((a, b) => (b.heat_score || 0) - (a.heat_score || 0));
    if (sort === 'account') out.sort((a, b) => String(a.account || '').localeCompare(String(b.account || '')) || (b.heat_score || 0) - (a.heat_score || 0));
    if (sort === 'recent') out.sort((a, b) => String(b.release_date || '').localeCompare(String(a.release_date || '')));
    if (sort === 'duration') out.sort((a, b) => (a.duration || 0) - (b.duration || 0));
    return out;
  }

  function render() {
    const out = filtered();
    if (!out.length) { $('#list').innerHTML = '<div class="empty">没有匹配的视频</div>'; return; }
    $('#list').innerHTML = out.map((v, i) => {
      const a = v.analysis || {};
      const hookText = a.hook_short || '';
      return `<article class="item">
        <div class="ihead">
          <span class="num">${String(i + 1).padStart(2, '0')}</span>
          <h2>${esc(v.clean_title)}</h2>
          <span class="meta">${v.account ? `<b class="acct">@${esc(v.account)}</b> · ` : ''}${v.heat_score ? `热度${v.heat_score} · ` : ''}${Number(v.duration || 0).toFixed(1)}s · ${fmt(v.view_count)} 播放 · ${v.like_count != null ? fmt(v.like_count) + ' 赞' : ''}</span>
        </div>
        <div class="ibody">
          <div class="imedia">
            <video controls preload="none" playsinline poster="${esc(MP + 'thumbs/' + v.id + '.jpg')}" src="${esc(MP + 'clips/' + v.id + '.mp4')}"></video>
            <a href="${esc(MP + 'grids/' + v.id + '.jpg')}" target="_blank" rel="noopener" title="点击查看逐秒网格大图"><img loading="lazy" src="${esc(MP + 'grids/' + v.id + '.jpg')}" alt="逐秒网格图"></a>
          </div>
          <div class="itext">
            <div class="row detail"><b>内容</b><div>${esc(a.content_detail || a.content || '').replace(/\n/g, '<br>')}</div></div>
            <div class="row hook"><b>爆点</b><div>${esc(hookText)}</div></div>
          </div>
        </div>
        <div class="iprompt">
          <div class="prow">
            <b>${MODE === 'strict' ? 'Seedance 2.0 投喂版提示词' : 'Seedance 完整逆向档案'}</b>
            <span class="pbtns">
              <button class="copy" data-id="${esc(v.id)}" data-kind="prompt">复制提示词</button>
              <button class="copy" data-id="${esc(v.id)}" data-kind="dl">下载 .txt</button>
            </span>
          </div>
          ${MODE === 'strict' ? `<div class="params">界面参数（不写进提示词）：${Math.min(15, Math.max(4, Math.round(v.duration || 12)))}s · 9:16 · 720p · @图片1 上传原片首帧</div>` : ''}
          <pre>${esc(promptOf(v))}</pre>
        </div>
      </article>`;
    }).join('');
  }

  function bind() {
    ['#q', '#fAccount', '#fTier', '#fSort'].forEach(s => $(s).addEventListener(s === '#q' ? 'input' : 'change', () => { if (DATA) render(); }));
    document.addEventListener('click', (e) => {
      const c = e.target.closest('.copy[data-id]');
      if (c) {
        const v = (DATA.videos || []).find(x => x.id === c.dataset.id);
        if (!v) return;
        const kind = c.dataset.kind || 'prompt';
        const text = promptOf(v);
        if (kind === 'dl') downloadText(v.id + (MODE === 'strict' ? '_seedance2.txt' : '_archive.txt'), text);
        else copyText(text, c);
      }
      const m = e.target.closest('.mode[data-mode]');
      if (m) {
        MODE = m.dataset.mode;
        document.querySelectorAll('.mode').forEach(b => b.classList.toggle('on', b === m));
        $('#sub').textContent = MODE === 'strict'
          ? `${DATA.videos.length} 条原视频 · 2.0 投喂版：官方方言、无时间戳、内容不压缩`
          : `${DATA.videos.length} 条原视频 · 完整逆向档案：Hypit kits 块结构，供人读与二次改编`;
        render();
      }
    });
    $('#copyAll').addEventListener('click', (e) => {
      const all = (DATA.videos || []).map(v => `### ${v.clean_title}\n${promptOf(v)}`).join('\n\n');
      copyText(all, e.target);
      $('#hint').textContent = `已复制 ${DATA.videos.length} 组${MODE === 'strict' ? '2.0 投喂版' : '完整档案'}提示词`;
      setTimeout(() => { $('#hint').textContent = ''; }, 2400);
    });
    if (STATIC) {
      $('#refresh').style.display = 'none';
      document.querySelector('a.btn[download]').style.display = 'none';
    } else {
      $('#refresh').addEventListener('click', async () => {
        $('#hint').textContent = '样本更新中…';
        try {
          const r = await fetch('/api/collect', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ limit: 48, scrolls: 20 })
          }).then(x => x.json());
          if (!r.started) { $('#hint').textContent = r.reason || '已有任务在跑'; return; }
          const poll = setInterval(async () => {
            const s = await fetch('/api/collect/status').then(x => x.json()).catch(() => null);
            if (s && !s.running) {
              clearInterval(poll);
              $('#hint').textContent = '已更新';
              location.reload();
            }
          }, 2000);
        } catch (err) { $('#hint').textContent = '更新失败'; }
      });
    }
  }

  async function boot() {
    try {
      DATA = STATIC ? window.__DATA__ : await fetch('/api/dataset').then(r => r.json());
      if (DATA.error) throw new Error(DATA.error);
      const accts = [...new Set((DATA.videos || []).map(v => v.account).filter(Boolean))];
      // 合计播放现算：stats.total_views 是采集期快照，手动片源/补数据后为 0 或缺失
      const _vs = (DATA.videos || []).map(v => v.view_count).filter(x => x != null);
      const _sum = _vs.length ? fmt(_vs.reduce((a, b) => a + Number(b || 0), 0)) : '未采集';
      $('#sub').textContent = `${DATA.videos.length} 条 · ${accts.length} 个账号 · 合计 ${_sum} 播放 · 2.0 投喂版：官方方言、无时间戳、内容不压缩`;
      fillAccounts();
      bind();
      render();
    } catch (e) {
      $('#list').innerHTML = `<div class="empty">读取失败：${esc(e.message)}</div>`;
    }
  }

  boot();
})();
