// "Save image" on every card that holds a table, bracket or draft board. Renders the card to a
// PNG with no library: clone it with its computed styles inlined, wrap it in an SVG
// foreignObject with the Google fonts embedded, draw that to a canvas. Phones get the share
// sheet (Save Image); desktops get a download.
(function () {
  const PROPS = ['display', 'box-sizing', 'width', 'min-width', 'height', 'margin-top', 'margin-right', 'margin-bottom', 'margin-left',
    'padding-top', 'padding-right', 'padding-bottom', 'padding-left',
    'border-top-width', 'border-right-width', 'border-bottom-width', 'border-left-width',
    'border-top-style', 'border-right-style', 'border-bottom-style', 'border-left-style',
    'border-top-color', 'border-right-color', 'border-bottom-color', 'border-left-color',
    'border-top-left-radius', 'border-top-right-radius', 'border-bottom-left-radius', 'border-bottom-right-radius',
    'background-color', 'background-image', 'box-shadow', 'color', 'opacity',
    'font-family', 'font-size', 'font-weight', 'font-style', 'line-height', 'letter-spacing', 'text-align',
    'text-transform', 'text-decoration-line', 'text-overflow', 'white-space', 'vertical-align',
    'flex-direction', 'flex-wrap', 'flex-grow', 'flex-shrink', 'flex-basis', 'gap', 'align-items', 'justify-content',
    'grid-template-columns', 'border-collapse', 'border-spacing', 'table-layout',
    'top', 'right', 'bottom', 'left', 'transform', 'z-index', 'object-fit', 'object-position', 'overflow-wrap', 'word-break'];
  const SKIP = '.export-img, script';
  const BLOCK = /^(block|flex|grid|list-item)$/;
  // Images, icons and canvases have an intrinsic size; letting them go auto blows a 28px
  // headshot up to the photo's full size.
  const REPLACED = new Set(['IMG', 'SVG', 'svg', 'CANVAS', 'VIDEO', 'INPUT', 'PICTURE']);

  let fontCss = null;
  const toData = (blob) => new Promise(r => { const fr = new FileReader(); fr.onload = () => r(fr.result); fr.readAsDataURL(blob); });
  async function fonts() {
    if (fontCss != null) return fontCss;
    try {
      const link = [...document.querySelectorAll('link[rel=stylesheet]')].find(l => l.href.includes('fonts.googleapis'));
      const css = await (await fetch(link.href)).text();
      // Latin subset only; the others are megabytes nobody here reads.
      const blocks = css.split(/(?=\/\*)/).filter(b => /^\/\* latin \*\//.test(b));
      fontCss = (await Promise.all(blocks.map(async b => {
        const m = b.match(/url\(([^)]+)\)/);
        return m ? b.replace(m[0], `url(${await toData(await (await fetch(m[1])).blob())})`) : b;
      }))).join('\n');
    } catch { fontCss = ''; }
    return fontCss;
  }

  function cloneStyled(src) {
    const dst = src.cloneNode(false);
    if (src.nodeType !== 1) return dst;
    const cs = getComputedStyle(src);
    dst.removeAttribute('class'); dst.removeAttribute('id');
    // Block boxes size from their parent, so a table that scrolls on screen prints at full width.
    const replaced = REPLACED.has(src.tagName);
    const free = !replaced && BLOCK.test(cs.display);
    // Table parts keep the on-screen height of every row; drop it so a trimmed table shrinks.
    const tablePart = /^table-(row|row-group|header-group|footer-group)$|^table$/.test(cs.display);
    // Sticky and fixed only mean something inside a scroller; absolute and relative children
    // (badges, overlays) keep their place.
    const pos = /^(sticky|fixed)$/.test(cs.position) ? 'static' : cs.position;
    const size = replaced ? `;width:${src.getBoundingClientRect().width}px;height:${src.getBoundingClientRect().height}px;max-width:none;max-height:none`
      : ';max-width:none;max-height:none';
    dst.setAttribute('style', PROPS.map(p => (free && (p === 'width' || p === 'height' || p === 'min-width')) || (tablePart && p === 'height') ? `${p}:auto` : `${p}:${cs.getPropertyValue(p)}`).join(';')
      + `;overflow:visible;position:${pos}` + size);
    if (src.matches('.playoff-bracket-panel .br-games')) {
      dst.style.gridTemplateRows = cs.gridTemplateRows;
      dst.style.alignContent = cs.alignContent;
    } else if (src.matches('.playoff-bracket-panel .br-game')) {
      dst.style.gridRow = cs.gridRow;
      dst.style.height = cs.height;
      dst.style.alignSelf = cs.alignSelf;
    }
    // An SVG's insides draw from their own attributes; restyling each shape garbles icons.
    if (src.tagName.toLowerCase() === 'svg') { for (const c of src.childNodes) dst.appendChild(c.cloneNode(true)); return dst; }
    for (const c of src.childNodes) {
      if (c.nodeType === 1 && (c.matches(SKIP) || getComputedStyle(c).display === 'none')) continue;
      dst.appendChild(cloneStyled(c));
    }
    return dst;
  }

  async function inlineImages(root) {
    await Promise.all([...root.querySelectorAll('img')].map(async img => {
      // Sleeper's CDN sends no CORS header, so a direct fetch fails; a public image proxy that
      // does is the fallback. Anything still unreadable becomes a blank of the same size,
      // since a cross-origin image would taint the canvas.
      const src = img.currentSrc || img.src;
      let data = src && src.startsWith('data:') ? src : '';
      if (src && !data) for (const u of [src, `https://images.weserv.nl/?url=${encodeURIComponent(src.replace(/^https?:\/\//, ''))}`]) {
        try { const r = await fetch(u, { mode: 'cors' }); if (r.ok) { data = await toData(await r.blob()); break; } } catch {}
      }
      // Safari draws an <img> inside foreignObject at its natural size whatever its CSS says,
      // so every image becomes a fixed-size box painting the picture as a background.
      const box = document.createElement('div');
      box.setAttribute('style', img.getAttribute('style') + `;display:${/^(block|flex)$/.test(img.style.display) ? 'block' : 'inline-block'}`
        + (data ? `;background-image:url("${data}");background-size:${img.style.objectFit === 'contain' ? 'contain' : 'cover'};background-position:center;background-repeat:no-repeat` : ''));
      img.replaceWith(box);
    }));
  }

  async function render(node) {
    const w = Math.ceil(Math.max(node.scrollWidth, ...[...node.querySelectorAll('.table-wrap, .tbl-scroll, .rankings-table-scroll, .standings-table-wrap, .bracket-wrap, .draft-board, table.data')].map(e => e.scrollWidth + node.offsetWidth - e.clientWidth)));
    const clone = cloneStyled(node);
    // A long table prints its first 50 rows; past that the canvas cap shrinks the text to mush.
    clone.querySelectorAll('table').forEach(t => [...t.querySelectorAll(':scope > tbody > tr, :scope > tr')].slice(51).forEach(tr => tr.remove()));
    clone.style.width = `${w}px`; clone.style.margin = '0';
    await inlineImages(clone);
    const pad = 12, bg = 'transparent';
    const holder = document.createElement('div');
    holder.setAttribute('xmlns', 'http://www.w3.org/1999/xhtml');
    holder.setAttribute('style', `padding:${pad}px;background:${bg};display:inline-block`);
    holder.appendChild(clone);
    // Measure the real height off-screen before drawing.
    const probe = document.createElement('div');
    probe.style.cssText = 'position:fixed;left:-100000px;top:0';
    probe.appendChild(holder); document.body.appendChild(probe);
    const W = holder.offsetWidth, H = holder.offsetHeight;
    probe.remove();
    const xml = new XMLSerializer().serializeToString(holder);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}"><style>${await fonts()}</style><foreignObject width="100%" height="100%">${xml}</foreignObject></svg>`;
    const img = new Image();
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    await img.decode();
    // WebKit can paint a foreignObject before its backgrounds decode; a beat and a first throwaway draw fix it.
    await new Promise(r => setTimeout(r, 150));
    // iOS caps a canvas near 16M pixels.
    const scale = Math.min(2, Math.sqrt(16e6 / (W * H)));
    const cv = document.createElement('canvas');
    cv.width = Math.floor(W * scale); cv.height = Math.floor(H * scale);
    const ctx = cv.getContext('2d'); ctx.scale(scale, scale); ctx.drawImage(img, 0, 0); ctx.clearRect(0, 0, W, H); ctx.drawImage(img, 0, 0);
    return new Promise((res, rej) => cv.toBlob(b => b ? res(b) : rej(new Error('canvas empty')), 'image/png'));
  }

  const slug = (s) => (s || 'ff').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'ff';
  async function save(card, btn) {
    const label = btn.textContent;
    btn.disabled = true; btn.textContent = 'Saving…';
    try {
      const title = (card.querySelector('.card-title, h2, h3') || {}).textContent || document.title;
      const name = `${slug(title)}.png`;
      const file = new File([await render(card)], name, { type: 'image/png' });
      if (navigator.canShare && navigator.canShare({ files: [file] }) && matchMedia('(pointer: coarse)').matches) {
        await navigator.share({ files: [file], title }).catch(() => {});
      } else {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(file); a.download = name; a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      }
    } catch (e) { console.error('Save image failed', e); btn.textContent = 'Failed'; setTimeout(() => { btn.textContent = label; }, 2000); btn.disabled = false; return; }
    btn.textContent = label; btn.disabled = false;
  }

  function attach() {
    for (const el of document.querySelectorAll('#main table.data, #main table.standings-table, #main .bracket-wrap, #main .draft-board')) {
      const host = el.closest('.table-wrap, .tbl-scroll, .rankings-table-scroll, .standings-table-wrap, .draft-board-wrap') || el;
      const card = el.closest('.card') || host;
      const hasRow = card === host
        ? Boolean(host.nextElementSibling && host.nextElementSibling.classList.contains('export-img-row'))
        : Boolean(card.querySelector(':scope > .export-img-row'));
      if (hasRow) continue;
      const btn = document.createElement('button');
      btn.type = 'button'; btn.className = 'toggle export-img'; btn.textContent = 'Save image';
      btn.title = 'Save this card as a PNG';
      btn.addEventListener('click', (e) => { e.stopPropagation(); save(card, btn); });
      const row = document.createElement('div'); row.className = 'export-img-row export-img'; row.appendChild(btn);
      if (card === host) host.after(row); else card.appendChild(row);
    }
  }
  let t = 0;
  const main = document.getElementById('main');
  if (main) {
    new MutationObserver(() => { clearTimeout(t); t = setTimeout(attach, 250); }).observe(main, { childList: true, subtree: true });
    setTimeout(attach, 250);
  }
  window.exportCardImage = (card) => render(card);
})();
