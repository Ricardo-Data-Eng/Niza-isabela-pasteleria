/* Vitrina de inicio: consulta pública de cursos; sin cambios en compra o tracking. */
(() => {
  'use strict';
  const grid = document.getElementById('nh-cursos');
  const desde = document.getElementById('nh-precio-desde');
  if (!grid) return;
  const money = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN', minimumFractionDigits: 0, maximumFractionDigits: 2 });
  const price = v => (v === null || v === undefined || (typeof v === 'string' && !v.trim()) || (typeof v !== 'number' && typeof v !== 'string')) ? NaN : Number(v);
  const valid = n => Number.isFinite(n) && n >= 0;
  const format = n => `${money.format(n)} MXN`;
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function card(c) {
    const link = el('a', 'nh-course');
    link.href = 'cursos.html';
    link.setAttribute('aria-label', `Consultar ${c.nombre} en la página de cursos`);
    const media = el('div', 'nh-course-media');
    media.append(el('span', '', 'Recetario Niza Isabela'));
    if (typeof c.portada_url === 'string' && c.portada_url) {
      try {
        const url = new URL(c.portada_url, document.baseURI);
        if (url.protocol === 'https:' || (url.protocol === 'http:' && url.origin === location.origin)) {
          const img = el('img');
          img.src = url.href;
          img.alt = '';
          img.loading = 'lazy';
          img.decoding = 'async';
          img.addEventListener('error', () => img.remove(), { once: true });
          media.append(img);
        }
      } catch (_) { /* Conserva el fondo de respaldo. */ }
    }
    media.append(el('span', 'nh-course-badge', 'PDF'));
    const body = el('div', 'nh-course-body');
    body.append(el('span', 'nh-course-label', 'Recetario digital'), el('h3', '', c.nombre));
    const p = el('p', 'nh-course-price');
    const final = price(c.precio_final), original = price(c.precio_original);
    if (valid(final)) {
      if (c.tiene_descuento === true && valid(original) && original > final) p.append(el('del', '', format(original)));
      p.append(el('span', '', format(final)));
    } else p.textContent = 'Consulta el precio';
    body.append(p, el('span', 'nh-course-action', 'Descubrir curso →'));
    link.append(media, body);
    return link;
  }
  function status(text) { grid.replaceChildren(el('p', 'nh-status', text)); }
  async function load() {
    try {
      if (typeof fetchCursos !== 'function') throw new Error('No se encuentra la función de cursos');
      const data = await fetchCursos();
      if (!Array.isArray(data)) throw new Error('Respuesta inesperada');
      const courses = data.filter(c => c && typeof c.nombre === 'string' && c.nombre.trim() && c.activo !== false && c.activo !== 0);
      const prices = courses.map(c => price(c.precio_final)).filter(valid);
      if (desde && prices.length) desde.textContent = `Recetarios digitales desde ${format(Math.min(...prices))}`;
      if (!courses.length) { status('Próximamente encontrarás nuevos recetarios aquí.'); return; }
      grid.replaceChildren(...courses.slice(0, 3).map(card));
    } catch (_) {
      status('No pudimos cargar los cursos destacados. Puedes consultar todos los cursos en el enlace de abajo.');
    } finally { grid.setAttribute('aria-busy', 'false'); }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load, { once: true });
  else load();
})();
