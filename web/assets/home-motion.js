/** Homepage-only interactions. No animation CDN or framework required. */
const motionPreference = () => window.matchMedia('(prefers-reduced-motion: reduce)');

export function initHero(hero, slides) {
  if (!hero || slides.length < 2) return;
  const photos = [...hero.querySelectorAll('[data-hero-photo]')];
  const destination = hero.querySelector('.hero-destination');
  const location = hero.querySelector('[data-hero-location]');
  const category = hero.querySelector('[data-hero-category]');
  const credit = hero.querySelector('[data-hero-credit]');
  const duration = 2000;
  const fadeDuration = 1800;
  const nativeFade = typeof photos[0]?.animate === 'function';
  let current = 0, captionTimer, fade;
  if (nativeFade) hero.classList.add('has-native-fade');

  hero.dataset.slideshow = 'running';
  hero.dataset.slideCount = String(slides.length);
  hero.dataset.slideIndex = '0';

  function updateCaption() {
    const slide = slides[current];
    location.textContent = slide.label;
    category.textContent = slide.d.country + ' · ' + slide.d.theme;
    credit.textContent = slide.credit.credit + ' · ' + slide.credit.license;
    destination.classList.remove('caption-dissolving');
  }

  function advance() {
    // Preserve the current frame until another decoded image is available.
    let next = current;
    for (let offset = 1; offset < photos.length; offset++) {
      const candidate = (current + offset) % photos.length;
      const image = photos[candidate].querySelector('img');
      if (image.complete && image.naturalWidth > 0) { next = candidate; break; }
    }
    if (next === current) return;
    // Cancel the completed animation before reassigning stacking layers.
    // The outgoing layer remains fully opaque underneath the incoming one.
    fade?.cancel();
    const previous = current;
    current = next;
    photos.forEach((photo, i) => {
      photo.classList.remove('is-initial');
      photo.classList.toggle('is-active', i === current);
      photo.classList.toggle('is-previous', i === previous);
    });
    // Drive opacity directly with the Web Animations API, rather than a CSS
    // class animation that can be shortened by a global reduced-motion rule.
    // The opacity-only dissolve is gentle even with reduced motion enabled;
    // CSS still disables the spatial zoom in that mode.
    if (nativeFade) {
      fade = photos[current].animate(
        [{ opacity: 0 }, { opacity: 1 }],
        { duration: fadeDuration, easing: 'linear', fill: 'both' },
      );
    }
    hero.dataset.slideIndex = String(current);
    clearTimeout(captionTimer);
    destination.classList.add('caption-dissolving');
    captionTimer = setTimeout(updateCaption, fadeDuration / 2);
  }

  // An independent clock: no hover, keyboard focus, scroll/visibility or OS
  // preference condition can silently disable the homepage photo rotation.
  const timer = window.setInterval(advance, duration);
  window.addEventListener('pagehide', e => {
    if (!e.persisted) {
      clearInterval(timer);
      clearTimeout(captionTimer);
      fade?.cancel();
    }
  }, { once: true });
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
