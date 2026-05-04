'use strict';

const PUBLIC_URL = 'https://pub-08af02dcf9a74f79aa2af9c163360c90.r2.dev';
let labelData = null;   // the loaded JSON
let showBboxes = false;
const visibleFlags = new Set(['none', 'crowd', 'reflected', 'rendition', 'text']);
let currentImages = []; // images for current search result
let currentEntry = null;
let currentModalIndex = -1; // currently open modal image index
let imgObserver = null; // IntersectionObserver for lazy loading
let statsData = null;   // per-class stats for chart

// ── Load JSON once ──
async function ensureData() {
    if (labelData) return true;
    try {
        const res = await fetch('data/label_to_images.json');
        if (!res.ok) throw new Error('HTTP ' + res.status);
        labelData = await res.json();
        buildStatsData();
        return true;
    } catch (e) {
        return false;
    }
}

// ── Resolve query → label entry ──
function resolveQuery(raw) {
    if (!labelData) return null;
    const q = (raw || '').trim();
    if (!q) return null;

    // Try integer label first (including -1 and -2)
    const num = Number(q);
    if (Number.isInteger(num) && String(num) in labelData) {
        return { label: String(num), ...labelData[String(num)] };
    }

    // Try exact class_name match (case-insensitive)
    const lower = q.toLowerCase();
    for (const [label, entry] of Object.entries(labelData)) {
        if ((entry.class_name || '').toLowerCase() === lower) {
            return { label, ...entry };
        }
    }

    // Try partial class_name match
    for (const [label, entry] of Object.entries(labelData)) {
        if ((entry.class_name || '').toLowerCase().includes(lower)) {
            return { label, ...entry };
        }
    }

    return null;
}

// ── Build image URL ──
function imageUrl(imgObj) {
    return PUBLIC_URL + '/' + imgObj.original_class + '/' + imgObj.image;
}

// ── IntersectionObserver for lazy loading ──
function getImgObserver() {
    if (imgObserver) return imgObserver;
    imgObserver = new IntersectionObserver(entries => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const img = entry.target;
                if (img.dataset.src) {
                    img.src = img.dataset.src;
                    delete img.dataset.src;
                    imgObserver.unobserve(img);
                }
            }
        });
    }, { rootMargin: '300px' });
    return imgObserver;
}

// ── Render results ──
function renderResults(entry) {
    currentEntry = entry;
    currentImages = entry.images || [];

    // Heading
    document.getElementById('resultsHeading').textContent =
        'Label ' + entry.label + ': ' + entry.class_name;
    document.getElementById('resultsMeta').innerHTML =
        '<strong>' + currentImages.length + '</strong> image' +
        (currentImages.length !== 1 ? 's' : '');

    const grid = document.getElementById('imageGrid');
    grid.innerHTML = '';

    if (currentImages.length === 0) {
        grid.innerHTML = '<div class="info-msg">No images for this class.</div>';
        return;
    }

    const observer = getImgObserver();
    currentImages.forEach((imgObj, i) => {
        const card = document.createElement('div');
        card.className = 'image-card';
        card.dataset.index = i;

        const img = document.createElement('img');
        // Use IntersectionObserver lazy loading with prefetch ahead of viewport
        img.dataset.src = imageUrl(imgObj);
        img.alt = imgObj.original_class_name || entry.class_name;
        observer.observe(img);

        const bboxLayer = document.createElement('div');
        bboxLayer.className = 'bbox-layer';

        const hoverInfo = document.createElement('div');
        hoverInfo.className = 'card-hover-info';
        hoverInfo.innerHTML =
            '<div class="card-filename">' + escHtml(imgObj.image) + '</div>' +
            '<div class="card-annotator">by ' + escHtml(imgObj.annotator || '—') + '</div>';

        card.appendChild(img);
        card.appendChild(bboxLayer);
        card.appendChild(hoverInfo);
        grid.appendChild(card);

        card.addEventListener('click', () => openModal(i));

        // Draw bboxes when image loads
        img.addEventListener('load', () => drawCardBbox(card, img, bboxLayer, imgObj));
        if (img.complete) drawCardBbox(card, img, bboxLayer, imgObj);
    });
    updateCardVisibility();
}

// ── Bbox flag filter ──
function imagePassesFilter(imgObj) {
    if (!showBboxes) return true;
    const bboxes = imgObj.bboxes || [];
    if (bboxes.length === 0) return true;
    return bboxes.some(bbox => bbox && bboxPassesFilter(bbox));
}

function updateCardVisibility() {
    const grid = document.getElementById('imageGrid');
    let visible = 0;
    grid.querySelectorAll('.image-card').forEach(card => {
        const imgObj = currentImages[Number(card.dataset.index)];
        const show = !imgObj || imagePassesFilter(imgObj);
        card.style.display = show ? '' : 'none';
        if (show) visible++;
    });
    const total = currentImages.length;
    document.getElementById('resultsMeta').innerHTML =
        '<strong>' + visible + '</strong>' +
        (visible !== total ? ' of ' + total : '') +
        ' image' + (total !== 1 ? 's' : '');
}

function bboxPassesFilter(bbox) {
    const flags = [];
    if (bbox.crowd_flag)      flags.push('crowd');
    if (bbox.reflected_flag)  flags.push('reflected');
    if (bbox.rendition_flag)  flags.push('rendition');
    if (bbox.ocr_needed_flag) flags.push('text');
    if (flags.length === 0)   flags.push('none');
    return flags.some(f => visibleFlags.has(f));
}

// ── Bbox flag → color ──
function getBboxColor(bbox) {
    const C = bbox.crowd_flag      || false;
    const R = bbox.reflected_flag  || false;
    const N = bbox.rendition_flag  || false;
    const T = bbox.ocr_needed_flag || false;

    // Colors matched to annotation app legend
    if ( C && R && N && T) return '#bfcc70'; // Crowd + Reflected + Rendition + Text
    if ( C && R && N     ) return '#44bb55'; // Crowd + Reflected + Rendition
    if ( C && R &&  T    ) return '#aa66bb'; // Crowd + Reflected + Text
    if ( C &&  N && T    ) return '#ccbb33'; // Crowd + Rendition + Text
    if (  R && N && T    ) return '#ff99bb'; // Reflected + Rendition + Text
    if ( C && R          ) return '#3344cc'; // Crowd + Reflected
    if ( C &&  N         ) return '#cc88ff'; // Crowd + Rendition
    if ( C &&       T    ) return '#bb55dd'; // Crowd + Text
    if (  R && N         ) return '#ff6633'; // Reflected + Rendition
    if (  R &&      T    ) return '#77ccaa'; // Reflected + Text
    if (       N && T    ) return '#ffaa88'; // Rendition + Text
    if ( C               ) return '#9933cc'; // Crowd
    if (  R              ) return '#00bbcc'; // Reflected Object
    if (       N         ) return '#ff5500'; // Rendition
    if (            T    ) return '#aaaaaa'; // Text based
    return '#ff5050';                         // no flags (default)
}

function hexToRgba(hex, alpha) {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    return 'rgba(' + r + ',' + g + ',' + b + ',' + alpha + ')';
}

// ── Draw bbox on a card ──
function drawCardBbox(card, img, layer, imgObj) {
    layer.innerHTML = '';
    if (!showBboxes) return;
    const bboxes = imgObj.bboxes || [];
    if (!bboxes.length) return;
    bboxes.forEach(bbox => {
        if (!bbox) return;
        const coords = bbox.coordinates;
        if (!coords || coords.length < 4) return;
        drawRect(layer, img, coords, getBboxColor(bbox));
    });
}

function drawRect(layer, img, coords, color) {
    color = color || '#ff5050';
    const [x1, y1, x2, y2] = coords;
    const nw = img.naturalWidth;
    const nh = img.naturalHeight;
    if (!nw || !nh) return;
    const dw = img.clientWidth;
    const dh = img.clientHeight;
    // object-fit: cover → uniform scale that fills container
    const scale = Math.max(dw / nw, dh / nh);
    const dispW = nw * scale;
    const dispH = nh * scale;
    const ox = (dw - dispW) / 2;
    const oy = (dh - dispH) / 2;
    const rect = document.createElement('div');
    rect.className = 'bbox-rect';
    rect.style.borderColor = color;
    rect.style.background  = hexToRgba(color, 0.08);
    rect.style.left   = (x1 * scale + ox) + 'px';
    rect.style.top    = (y1 * scale + oy) + 'px';
    rect.style.width  = Math.max(0, (x2 - x1) * scale) + 'px';
    rect.style.height = Math.max(0, (y2 - y1) * scale) + 'px';
    layer.appendChild(rect);
}

// ── Redraw all card bboxes ──
function refreshAllCardBboxes() {
    const grid = document.getElementById('imageGrid');
    const cards = grid.querySelectorAll('.image-card');
    cards.forEach(card => {
        const i = Number(card.dataset.index);
        const imgObj = currentImages[i];
        if (!imgObj) return;
        const img = card.querySelector('img');
        const layer = card.querySelector('.bbox-layer');
        drawCardBbox(card, img, layer, imgObj);
        // Image not yet loaded — retry once it does
        if (!img.naturalWidth) {
            img.addEventListener('load', () => drawCardBbox(card, img, layer, imgObj), { once: true });
        }
    });
}

// ── Modal ──
function openModal(index) {
    const imgObj = currentImages[index];
    if (!imgObj) return;

    currentModalIndex = index;

    const modal = document.getElementById('imageModal');
    const img = document.getElementById('modalImg');
    const layer = document.getElementById('modalBboxLayer');
    const meta = document.getElementById('modalMeta');
    const counter = document.getElementById('modalCounter');
    const prevBtn = document.getElementById('modalPrev');
    const nextBtn = document.getElementById('modalNext');

    img.src = imageUrl(imgObj);
    img.alt = imgObj.original_class_name || '';
    layer.innerHTML = '';

    // Update navigation buttons and counter
    prevBtn.disabled = index <= 0;
    nextBtn.disabled = index >= currentImages.length - 1;
    counter.textContent = 'Image ' + (index + 1) + ' / ' + currentImages.length;

    // Metadata
    const rows = [
        ['Image name', imgObj.image],
        ['Original class name', imgObj.original_class_name || '—'],
        ['Annotator', imgObj.annotator || '—'],
        ['Original class', imgObj.original_class || '—'],
    ];
    meta.innerHTML = rows.map(([k, v]) =>
        '<div class="modal-meta-row">' +
        '<span class="modal-meta-key">' + escHtml(k) + '</span>' +
        '<span class="modal-meta-val">' + escHtml(v) + '</span>' +
        '</div>'
    ).join('');

    modal.classList.add('open');
    document.body.style.overflow = 'hidden';

    // Draw bbox after image load
    img.onload = () => drawModalBbox(img, layer, imgObj);
    if (img.complete) drawModalBbox(img, layer, imgObj);
}

function drawModalBbox(img, layer, imgObj) {
    layer.innerHTML = '';
    if (!showBboxes) return;
    const bboxes = imgObj.bboxes || [];
    if (!bboxes.length) return;
    bboxes.forEach(bbox => {
        if (!bbox) return;
        const coords = bbox.coordinates;
        if (!coords || coords.length < 4) return;
        drawModalRect(layer, img, coords, getBboxColor(bbox));
    });
}

function drawModalRect(layer, img, coords, color) {
    color = color || '#ff5050';
    const [x1, y1, x2, y2] = coords;
    const nw = img.naturalWidth;
    const nh = img.naturalHeight;
    if (!nw || !nh) return;
    const dw = img.clientWidth;
    const dh = img.clientHeight;
    const scaleX = dw / nw;
    const scaleY = dh / nh;
    // Calculate offset of image within the bbox-layer container
    const layerRect = layer.getBoundingClientRect();
    const imgRect = img.getBoundingClientRect();
    const ox = imgRect.left - layerRect.left;
    const oy = imgRect.top - layerRect.top;
    const rect = document.createElement('div');
    rect.className = 'bbox-rect';
    rect.style.borderColor = color;
    rect.style.background  = hexToRgba(color, 0.08);
    rect.style.left   = (x1 * scaleX + ox) + 'px';
    rect.style.top    = (y1 * scaleY + oy) + 'px';
    rect.style.width  = Math.max(0, (x2 - x1) * scaleX) + 'px';
    rect.style.height = Math.max(0, (y2 - y1) * scaleY) + 'px';
    layer.appendChild(rect);
}

function closeModal() {
    const modal = document.getElementById('imageModal');
    modal.classList.remove('open');
    document.body.style.overflow = '';
    document.getElementById('modalImg').src = '';
    document.getElementById('modalBboxLayer').innerHTML = '';
    currentModalIndex = -1;
}

// ── Search logic ──
async function doSearch(query, errorEl) {
    errorEl.textContent = '';
    const ok = await ensureData();
    if (!ok) {
        errorEl.textContent = 'No results found or invalid query.';
        return;
    }
    const entry = resolveQuery(query);
    if (!entry) {
        errorEl.textContent = 'No results found or invalid query.';
        return;
    }
    // Update URL with resolved label
    const url = new URL(window.location.href);
    url.searchParams.set('search', entry.label);
    history.pushState(null, '', url.toString());

    // First successful search: hide hero, show header+results
    const hero = document.getElementById('hero');
    const header = document.getElementById('app-header');
    const results = document.getElementById('results');
    hero.classList.add('hidden');
    header.classList.add('visible');
    results.classList.add('visible');
    // Sync header input
    document.getElementById('headerInput').value = query;
    document.getElementById('header-error').textContent = '';
    // Render
    renderResults(entry);
    window.scrollTo({ top: 0 });
}

// ── Autocomplete ──
function getMatches(query) {
    if (!labelData || !query.trim()) return [];
    const q = query.trim().toLowerCase();
    const results = [];

    // Numeric label match
    const num = Number(q);
    if (Number.isInteger(num) && String(num) in labelData) {
        const entry = labelData[String(num)];
        results.push({ label: String(num), class_name: entry.class_name || '' });
    }

    // Exact, then starts-with, then contains class_name matches
    const passes = [
        name => name === q,
        name => name.startsWith(q),
        name => name.includes(q),
    ];
    for (const pass of passes) {
        for (const [label, entry] of Object.entries(labelData)) {
            if (results.length >= 8) break;
            const name = (entry.class_name || '').toLowerCase();
            if (pass(name) && !results.find(r => r.label === label)) {
                results.push({ label, class_name: entry.class_name || '' });
            }
        }
        if (results.length >= 8) break;
    }

    return results;
}

function setupAutocomplete(inputEl, dropdownEl, errorEl) {
    let activeIndex = -1;

    function getItems() { return dropdownEl.querySelectorAll('.autocomplete-item'); }

    function navigate(dir) {
        const items = getItems();
        if (!items.length) return;
        if (activeIndex >= 0) items[activeIndex].classList.remove('active');
        activeIndex += dir;
        if (activeIndex < 0) activeIndex = items.length - 1;
        if (activeIndex >= items.length) activeIndex = 0;
        items[activeIndex].classList.add('active');
        items[activeIndex].scrollIntoView({ block: 'nearest' });
    }

    function hide() {
        dropdownEl.classList.remove('open');
        dropdownEl.innerHTML = '';
        activeIndex = -1;
    }

    function selectItem(m) {
        inputEl.value = m.class_name || m.label;
        hide();
        doSearch(inputEl.value, errorEl);
    }

    inputEl.addEventListener('input', async () => {
        await ensureData();
        const matches = getMatches(inputEl.value);
        if (!matches.length) { hide(); return; }
        activeIndex = -1;
        dropdownEl.innerHTML = '';
        matches.forEach(m => {
            const item = document.createElement('div');
            item.className = 'autocomplete-item';
            item.innerHTML =
                '<span class="autocomplete-item-label">' + escHtml(m.label) + '</span>' +
                '<span class="autocomplete-item-name">' + escHtml(m.class_name) + '</span>';
            item.addEventListener('mousedown', e => { e.preventDefault(); selectItem(m); });
            dropdownEl.appendChild(item);
        });
        dropdownEl.classList.add('open');
    });

    inputEl.addEventListener('keydown', e => {
        const isOpen = dropdownEl.classList.contains('open');
        if (e.key === 'ArrowDown') {
            if (isOpen) { e.preventDefault(); navigate(1); }
        } else if (e.key === 'ArrowUp') {
            if (isOpen) { e.preventDefault(); navigate(-1); }
        } else if (e.key === 'Enter') {
            if (isOpen && activeIndex >= 0) {
                e.preventDefault();
                e.stopImmediatePropagation();
                const items = getItems();
                items[activeIndex]?.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
            } else {
                hide();
                doSearch(inputEl.value, errorEl);
            }
        } else if (e.key === 'Escape') {
            if (isOpen) { e.preventDefault(); hide(); }
        }
    });

    inputEl.addEventListener('blur', () => { setTimeout(hide, 150); });
}

setupAutocomplete(
    document.getElementById('heroInput'),
    document.getElementById('heroDropdown'),
    document.getElementById('heroError')
);
setupAutocomplete(
    document.getElementById('headerInput'),
    document.getElementById('headerDropdown'),
    document.getElementById('header-error')
);

// ── Wire up hero search ──
document.getElementById('heroBtn').addEventListener('click', () => {
    doSearch(document.getElementById('heroInput').value, document.getElementById('heroError'));
});
document.getElementById('heroInput').addEventListener('keydown', e => {
    if (e.key === 'Enter') {
        doSearch(document.getElementById('heroInput').value, document.getElementById('heroError'));
    }
});

// ── Header title → back to home ──
function goHome() {
    const hero = document.getElementById('hero');
    const header = document.getElementById('app-header');
    const results = document.getElementById('results');
    hero.classList.remove('hidden');
    header.classList.remove('visible');
    results.classList.remove('visible');
    const url = new URL(window.location.href);
    url.searchParams.delete('search');
    history.pushState(null, '', url.toString());
    document.getElementById('heroInput').value = '';
    document.getElementById('heroError').textContent = '';
}
document.getElementById('headerTitle').addEventListener('click', goHome);
document.getElementById('headerTitle').addEventListener('keydown', e => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); goHome(); }
});

// ── Wire up header search ──
document.getElementById('headerBtn').addEventListener('click', () => {
    doSearch(document.getElementById('headerInput').value, document.getElementById('header-error'));
});

// ── BBox toggle ──
function redrawAllBboxes() {
    updateCardVisibility();
    refreshAllCardBboxes();
    const modal = document.getElementById('imageModal');
    if (modal.classList.contains('open') && currentModalIndex >= 0) {
        const img = document.getElementById('modalImg');
        const layer = document.getElementById('modalBboxLayer');
        const imgObj = currentImages[currentModalIndex];
        if (imgObj) drawModalBbox(img, layer, imgObj);
    }
}

document.getElementById('bboxToggle').addEventListener('change', function () {
    showBboxes = this.checked;
    document.getElementById('bbox-filters').style.display = showBboxes ? 'flex' : 'none';
    redrawAllBboxes();
});

// ── Flag filter chips ──
document.getElementById('bbox-filters').addEventListener('change', function (e) {
    const cb = e.target;
    if (!cb.dataset.flag) return;
    if (cb.checked) visibleFlags.add(cb.dataset.flag);
    else            visibleFlags.delete(cb.dataset.flag);
    updateFilterAllBtn();
    redrawAllBboxes();
});

function updateFilterAllBtn() {
    const chips = document.querySelectorAll('#bbox-filters input[data-flag]');
    const allChecked = [...chips].every(cb => cb.checked);
    document.getElementById('filterAllBtn').textContent = allChecked ? 'Deselect all' : 'Select all';
}

document.getElementById('filterAllBtn').addEventListener('click', function () {
    const chips = document.querySelectorAll('#bbox-filters input[data-flag]');
    const allChecked = [...chips].every(cb => cb.checked);
    chips.forEach(cb => {
        cb.checked = !allChecked;
        if (!allChecked) visibleFlags.add(cb.dataset.flag);
        else             visibleFlags.delete(cb.dataset.flag);
    });
    updateFilterAllBtn();
    redrawAllBboxes();
});

// ── Modal close & navigation ──
document.getElementById('modalClose').addEventListener('click', closeModal);
document.getElementById('imageModal').addEventListener('click', e => {
    if (e.target === document.getElementById('imageModal')) closeModal();
});
document.getElementById('modalPrev').addEventListener('click', () => {
    if (currentModalIndex > 0) openModal(currentModalIndex - 1);
});
document.getElementById('modalNext').addEventListener('click', () => {
    if (currentModalIndex < currentImages.length - 1) openModal(currentModalIndex + 1);
});
document.addEventListener('keydown', e => {
    const modal = document.getElementById('imageModal');
    if (!modal.classList.contains('open')) return;
    if (e.key === 'Escape') {
        closeModal();
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (currentModalIndex > 0) openModal(currentModalIndex - 1);
    } else if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
        e.preventDefault();
        if (currentModalIndex < currentImages.length - 1) openModal(currentModalIndex + 1);
    }
});

// ── Theme toggle ──
function applyTheme(theme) {
    document.documentElement.dataset.theme = theme;
    const btn = document.getElementById('themeBtn');
    btn.textContent = theme === 'dark' ? '☀️' : '🌙';
    btn.title = theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode';
    localStorage.setItem('theme', theme);
    // Re-render stats chart with updated colors
    if (statsData) renderStatsChart();
}
// Apply saved theme on load (default: light)
applyTheme(localStorage.getItem('theme') || 'light');
document.getElementById('themeBtn').addEventListener('click', () => {
    applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
});

// ── Dataset Statistics ──

function buildStatsData() {
    if (!labelData) return;
    statsData = [];
    for (let i = 0; i < 1000; i++) {
        const entry = labelData[String(i)];
        statsData.push({
            label: i,
            class_name: entry ? (entry.class_name || '—') : '—',
            count: entry ? (entry.images || []).length : 0
        });
    }
    document.getElementById('statsLoading').style.display = 'none';
    const canvas = document.getElementById('statsCanvas');
    canvas.style.display = 'block';
    // Defer render until browser has laid out the canvas
    requestAnimationFrame(renderStatsChart);
}

function lerpColor(c1, c2, t) {
    const r1 = parseInt(c1.slice(1, 3), 16), g1 = parseInt(c1.slice(3, 5), 16), b1 = parseInt(c1.slice(5, 7), 16);
    const r2 = parseInt(c2.slice(1, 3), 16), g2 = parseInt(c2.slice(3, 5), 16), b2 = parseInt(c2.slice(5, 7), 16);
    return 'rgb(' + Math.round(r1 + (r2 - r1) * t) + ',' + Math.round(g1 + (g2 - g1) * t) + ',' + Math.round(b1 + (b2 - b1) * t) + ')';
}

function renderStatsChart() {
    const canvas = document.getElementById('statsCanvas');
    if (!canvas || !statsData) return;
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.offsetWidth;
    const h = canvas.offsetHeight;
    if (!w || !h) return;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    const ctx = canvas.getContext('2d');
    ctx.scale(dpr, dpr);
    const maxCount = Math.max(...statsData.map(d => d.count), 1);
    const barW = w / statsData.length;
    const isDark = document.documentElement.dataset.theme !== 'light';
    const colorLow  = isDark ? '#0b4d2a' : '#b7ecd4';
    const colorHigh = '#2fbf91';
    ctx.clearRect(0, 0, w, h);
    statsData.forEach((d, i) => {
        const t = d.count / maxCount;
        const barH = t * h;
        ctx.fillStyle = lerpColor(colorLow, colorHigh, t);
        ctx.fillRect(i * barW, h - barH, Math.max(barW, 0.5), barH);
    });
}

// Stats canvas interactions
const statsCanvas = document.getElementById('statsCanvas');
const statsTooltip = document.getElementById('statsTooltip');
const TOOLTIP_SAFE_MARGIN = 210; // max tooltip width + offset buffer

function statsBarIndexFromEvent(e) {
    const rect = statsCanvas.getBoundingClientRect();
    const x = e.clientX - rect.left;
    return Math.min(Math.floor(x / rect.width * statsData.length), statsData.length - 1);
}

statsCanvas.addEventListener('mousemove', e => {
    if (!statsData) return;
    const idx = statsBarIndexFromEvent(e);
    if (idx < 0) return;
    const d = statsData[idx];
    statsTooltip.innerHTML =
        '<span class="stats-tooltip-label">Class ' + d.label + '</span><br>' +
        escHtml(d.class_name) + '<br>Images: ' + d.count;
    statsTooltip.classList.add('visible');
    // Position tooltip near cursor but keep it on screen
    const tx = Math.min(e.clientX + 14, window.innerWidth - TOOLTIP_SAFE_MARGIN);
    statsTooltip.style.left = tx + 'px';
    statsTooltip.style.top  = (e.clientY - 10) + 'px';
});
statsCanvas.addEventListener('mouseleave', () => {
    statsTooltip.classList.remove('visible');
});
statsCanvas.addEventListener('click', e => {
    if (!statsData) return;
    const idx = statsBarIndexFromEvent(e);
    if (idx < 0) return;
    const d = statsData[idx];
    document.getElementById('heroInput').value = String(d.label);
    doSearch(String(d.label), document.getElementById('heroError'));
});

// ── Utility ──
function escHtml(str) {
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

// Redraw bboxes and stats chart on window resize
window.addEventListener('resize', () => {
    refreshAllCardBboxes();
    if (statsData) renderStatsChart();
});

// ── URL routing: auto-search on page load ──
(async function initFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const searchParam = params.get('search');
    if (searchParam) {
        document.getElementById('heroInput').value = searchParam;
        await doSearch(searchParam, document.getElementById('heroError'));
    } else {
        // Pre-load data in background so stats chart appears immediately
        ensureData();
    }
})();
