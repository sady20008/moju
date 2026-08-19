(function () {
  const grid = document.getElementById('products-grid');
  const searchInput = document.getElementById('search-input');
  const searchBtn = document.getElementById('search-btn');
  const filterBtns = document.querySelectorAll('.filter-btn');
  const jsPagination = document.getElementById('js-pagination');
  const serverPagination = document.getElementById('pagination');
  const liveIndicator = document.getElementById('live-indicator');
  const cfg = window.SITE_CONFIG || {};
  const t = cfg.t || {};

  let page = parseInt(new URLSearchParams(location.search).get('page') || '1', 10) || 1;
  let sort = 'latest';
  let minDiscount = null;
  let q = '';
  let loading = false;
  let filtering = false; // when user filters/searches, use API mode
  let latestKnownId = 0;

  document.querySelectorAll('.product-card[data-id]').forEach((el) => {
    const id = parseInt(el.dataset.id, 10);
    if (id > latestKnownId) latestKnownId = id;
  });

  function escapeHtml(s) {
    const d = document.createElement('div');
    d.textContent = s || '';
    return d.innerHTML;
  }

  function productCardHtml(p, isNew) {
    const discount = p.discount ? `<span class="badge discount">-${p.discount}%</span>` : '';
    const featured = p.is_featured ? `<span class="badge featured">${escapeHtml(t.featured || 'Featured')}</span>` : '';
    const newBadge = isNew ? `<span class="badge new-badge">${escapeHtml(t.new_badge || 'NEW')}</span>` : '';
    const price = p.price
      ? `<span class="price">${p.price} <small>${escapeHtml(t.egp || 'EGP')}</small></span>`
      : '';
    const time = p.published_cairo || '';
    const viewLabel = t.view_product || 'View';
    return `
      <article class="product-card${isNew ? ' highlight flash-in' : ''}" data-id="${p.id}" data-url="${escapeHtml(p.url)}">
        <a href="${escapeHtml(p.url)}" target="_blank" rel="noopener noreferrer" class="product-link">
          <div class="product-image-wrap">
            <img src="${escapeHtml(p.image || '/static/img/placeholder.svg')}" alt="" loading="lazy"
                 onerror="this.src='/static/img/placeholder.svg'">
            ${discount}${featured}${newBadge}
          </div>
          <div class="product-body">
            <h3 class="product-title">${escapeHtml(p.title)}</h3>
            <div class="product-meta">${price}</div>
            <div class="product-time"><time>🕒 ${escapeHtml(time)}</time></div>
          </div>
        </a>
        <div class="product-actions">
          <a href="${escapeHtml(p.url)}" target="_blank" rel="noopener" class="btn btn-primary btn-block">${escapeHtml(viewLabel)}</a>
        </div>
      </article>`;
  }

  function renderPagination(data) {
    if (!jsPagination) return;
    if (!filtering || data.pages <= 1) {
      jsPagination.style.display = 'none';
      if (serverPagination && !filtering) serverPagination.style.display = '';
      return;
    }
    if (serverPagination) serverPagination.style.display = 'none';
    jsPagination.style.display = 'flex';
    const prev = data.has_prev
      ? `<button type="button" class="btn btn-outline" data-goto="${data.page - 1}">${escapeHtml(t.prev_page || 'Prev')}</button>`
      : `<span class="btn btn-outline disabled">${escapeHtml(t.prev_page || 'Prev')}</span>`;
    const next = data.has_next
      ? `<button type="button" class="btn btn-outline" data-goto="${data.page + 1}">${escapeHtml(t.next_page || 'Next')}</button>`
      : `<span class="btn btn-outline disabled">${escapeHtml(t.next_page || 'Next')}</span>`;
    jsPagination.innerHTML = `
      ${prev}
      <span class="page-info">${escapeHtml(t.page || 'Page')} ${data.page} ${escapeHtml(t.of || 'of')} ${data.pages}</span>
      ${next}`;
    jsPagination.querySelectorAll('[data-goto]').forEach((btn) => {
      btn.addEventListener('click', () => {
        page = parseInt(btn.dataset.goto, 10);
        fetchProducts();
      });
    });
  }

  async function fetchProducts() {
    if (loading) return;
    loading = true;
    filtering = true;
    const params = new URLSearchParams({
      page: String(page),
      per_page: String(cfg.perPage || 24),
      sort: sort,
    });
    if (q) params.set('q', q);
    if (minDiscount) params.set('min_discount', String(minDiscount));

    try {
      const res = await fetch('/api/products?' + params.toString());
      const data = await res.json();
      grid.innerHTML = '';
      if (!data.products || data.products.length === 0) {
        grid.innerHTML = `<div class="empty-state"><p>${escapeHtml(t.no_products || 'No products')}</p></div>`;
      } else {
        data.products.forEach((p) => {
          grid.insertAdjacentHTML('beforeend', productCardHtml(p, false));
          if (p.id > latestKnownId) latestKnownId = p.id;
        });
      }
      renderPagination(data);
    } catch (e) {
      console.error(e);
    }
    loading = false;
  }

  function insertOrUpdateProduct(p) {
    if (!grid) return;
    // Only inject on page 1 without active search/filter for clean UX
    if (filtering && (q || minDiscount || sort !== 'latest')) return;
    if (page > 1 && !filtering) return;

    const empty = grid.querySelector('.empty-state');
    if (empty) empty.remove();

    const existing = grid.querySelector(`.product-card[data-id="${p.id}"]`)
      || grid.querySelector(`.product-card[data-url="${CSS.escape(p.url)}"]`);

    const html = productCardHtml(p, true);
    if (existing) {
      existing.outerHTML = html;
    } else {
      grid.insertAdjacentHTML('afterbegin', html);
      // Respect per-page: remove last card if over limit on page 1
      const perPage = cfg.perPage || 24;
      const cards = grid.querySelectorAll('.product-card');
      if (cards.length > perPage) {
        cards[cards.length - 1].remove();
      }
    }
    if (p.id > latestKnownId) latestKnownId = p.id;

    const nTitle = (p.is_update ? t.product_updated : t.new_product) || 'New!';
    if (window.showToast) {
      window.showToast(nTitle, p.title);
    }
    // Instant OS notification (no push server delay) while page is open
    if (window.showLocalNotif) {
      window.showLocalNotif(nTitle, p.title, '/?highlight=' + p.id);
    }
  }

  // ---- SSE real-time ----
  function connectSSE() {
    if (!window.EventSource) {
      startPolling();
      return;
    }
    try {
      const es = new EventSource('/api/stream');
      es.onopen = () => {
        if (liveIndicator) liveIndicator.classList.add('connected');
      };
      es.onmessage = (ev) => {
        try {
          const data = JSON.parse(ev.data);
          if (data.type === 'product' && data.product) {
            insertOrUpdateProduct(data.product);
          }
        } catch (e) {}
      };
      es.onerror = () => {
        if (liveIndicator) liveIndicator.classList.remove('connected');
        es.close();
        setTimeout(connectSSE, 3000);
      };
    } catch (e) {
      startPolling();
    }
  }

  function startPolling() {
    setInterval(async () => {
      try {
        const res = await fetch('/api/products/latest?since_id=' + latestKnownId);
        const data = await res.json();
        (data.products || []).reverse().forEach((p) => insertOrUpdateProduct(p));
        if (data.latest_id) latestKnownId = Math.max(latestKnownId, data.latest_id);
        if (liveIndicator) liveIndicator.classList.add('connected');
      } catch (e) {
        if (liveIndicator) liveIndicator.classList.remove('connected');
      }
    }, 2000);
  }

  connectSSE();

  function doSearch() {
    q = (searchInput && searchInput.value || '').trim();
    page = 1;
    fetchProducts();
  }

  if (searchBtn) searchBtn.addEventListener('click', doSearch);
  if (searchInput) {
    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        doSearch();
      }
    });
  }

  filterBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      filterBtns.forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      sort = btn.dataset.sort || 'latest';
      minDiscount = btn.dataset.minDiscount ? parseInt(btn.dataset.minDiscount, 10) : null;
      if (btn.dataset.minDiscount) sort = 'discount';
      page = 1;
      fetchProducts();
    });
  });
})();
