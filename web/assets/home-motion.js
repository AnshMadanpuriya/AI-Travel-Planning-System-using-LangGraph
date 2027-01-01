/** Homepage-only interactions. No animation CDN or framework required. */
const motionPreference = () => window.matchMedia('(prefers-reduced-motion: reduce)');

export function initHero(hero, slides) {
  if (!hero || slides.length < 2) return;
  const photos = [...hero.querySelectorAll('[data-hero-photo]')];
  const destination = hero.querySelector('.hero-destination');
  const location = hero.querySelector('[data-hero-location]');
  const category = hero.querySelector('[data-hero-category]');
  const link = hero.querySelector('[data-hero-link]');
  const credit = hero.querySelector('[data-hero-credit]');
  const preference = motionPreference();
  const duration = 1500;
  let current = 0, shownCaption = 0, timer, captionTimer, captionHovered = false, focused = false, inView = true;

  function updateCaption() {
    if (captionHovered || focused) { destination.classList.remove('caption-dissolving'); return; }
    const slide = slides[current];
    location.textContent = slide.label;
    category.textContent = slide.d.country + ' · ' + slide.d.theme;
    link.href = '/destinations/' + slide.d.id;
    credit.href = 'https://commons.wikimedia.org/wiki/File:' + encodeURIComponent(slide.credit.file);
    credit.textContent = slide.credit.credit + ' · ' + slide.credit.license;
    shownCaption = current;
    destination.classList.remove('caption-dissolving');
  }
  function schedule() {
    clearTimeout(timer);
    if (!captionHovered && !focused && shownCaption !== current && !captionTimer) updateCaption();
    if (!preference.matches && !document.hidden && inView && !captionHovered && !focused) {
      timer = setTimeout(advance, duration);
    }
  }
  function advance() {
    // Avoid a blank frame if an image is still downloading or unavailable.
    let next = current;
    for (let offset = 1; offset < photos.length; offset++) {
      const candidate = (current + offset) % photos.length;
      const image = photos[candidate].querySelector('img');
      if (image.complete && image.naturalWidth > 0) { next = candidate; break; }
    }
    if (next !== current) {
      const previous = current;
      current = next;
      photos.forEach((photo, i) => {
        photo.classList.remove('is-initial');
        photo.classList.toggle('is-active', i === current);
        photo.classList.toggle('is-previous', i === previous);
      });
      // Fade the caption out, swap when the incoming photo is dominant, then fade in.
      destination.classList.add('caption-dissolving');
      clearTimeout(captionTimer);
      captionTimer = setTimeout(() => { captionTimer = null; updateCaption(); }, 500);
    }
    schedule();
  }

  // The background never stops when the cursor is over the hero. Only freeze
  // the linked caption while it is being read or interacted with.
  destination.addEventListener('mouseenter', () => { captionHovered = true; schedule(); });
  destination.addEventListener('mouseleave', () => { captionHovered = false; schedule(); });
  hero.addEventListener('focusin', () => { focused = true; schedule(); });
  hero.addEventListener('focusout', e => {
    if (!hero.contains(e.relatedTarget)) { focused = false; schedule(); }
  });
  document.addEventListener('visibilitychange', schedule);
  preference.addEventListener('change', schedule);
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting && entry.intersectionRatio >= 0.15;
      schedule();
    }, { threshold: 0.15 });
    observer.observe(hero);
  }
  schedule();
}

export function initDestinationSuggestions(form, destinations) {
  const input = form.querySelector('[name=destination]');
  const list = form.querySelector('#home-destination-options');
  let suggestions = [], selected = -1;
  const normalize = val => String(val).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
  function close() {
    list.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    selected = -1;
  }
  function choose(index) {
    if (!suggestions[index]) return;
    input.value = suggestions[index].city;
    close();
    input.focus();
  }
  function highlight(index) {
    selected = index;
    [...list.children].forEach((item, i) => item.setAttribute('aria-selected', String(index === i)));
    if (index >= 0) {
      input.setAttribute('aria-activedescendant', 'home-suggestion-' + index);
      list.children[index].scrollIntoView({ block: 'nearest' });
    } else input.removeAttribute('aria-activedescendant');
  }
  function update() {
    const q = normalize(input.value.trim());
    const words = q.split(/\s+/).filter(Boolean);
    suggestions = destinations.filter(d => words.every(w =>
      normalize([d.name, d.city, d.country, ...d.aliases].join(' ')).includes(w)
    )).slice(0, 6);
    list.replaceChildren();
    selected = -1;
    input.removeAttribute('aria-activedescendant');
    if (!suggestions.length) return close();
    suggestions.forEach((d, i) => {
      const option = document.createElement('div');
      option.id = 'home-suggestion-' + i;
      option.setAttribute('role', 'option');
      option.setAttribute('aria-selected', 'false');
      option.className = 'home-suggestion';
      const img = document.createElement('img');
      img.src = '/assets/photos/' + d.id + '.jpg';
      img.alt = '';
      const info = document.createElement('div');
      const name = document.createElement('strong');
      name.textContent = d.name;
      const detail = document.createElement('small');
      detail.textContent = [d.city === d.name ? null : d.city, d.country].filter(Boolean).join(' · ');
      info.append(name, detail);
      option.append(img, info);
      option.addEventListener('pointerdown', e => e.preventDefault());
      option.addEventListener('click', () => choose(i));
      list.append(option);
    });
    list.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }
  input.addEventListener('input', update);
  input.addEventListener('focus', update);
  input.addEventListener('keydown', e => {
    if (e.key === 'Escape') { close(); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (list.hidden) update();
      if (suggestions.length) highlight(selected < 0 ? (e.key === 'ArrowDown' ? 0 : suggestions.length - 1) : (selected + (e.key === 'ArrowDown' ? 1 : -1) + suggestions.length) % suggestions.length);
    }
    if (e.key === 'Enter' && !list.hidden && selected >= 0) { e.preventDefault(); choose(selected); }
  });
  form.addEventListener('focusout', e => { if (e.target === input) close(); });
  document.addEventListener('pointerdown', e => { if (!e.target.closest('.home-destination-field')) close(); });
  form.addEventListener('submit', close);
}

export function initHomeReveal(root) {
  if (!('IntersectionObserver' in window) || motionPreference().matches) return;
  const targets = root.querySelectorAll('[data-home-reveal]');
  const observer = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        entry.target.classList.add('is-revealed');
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.09, rootMargin: '0px 0px -20px 0px' });
  targets.forEach(target => {
    target.classList.add('reveal-ready');
    observer.observe(target);
  });
  // Keyboard and anchor navigation must never leave focused content hidden.
  root.addEventListener('focusin', e => e.target.closest('[data-home-reveal]')?.classList.add('is-revealed'));
}
