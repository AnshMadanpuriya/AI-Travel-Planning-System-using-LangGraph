/** Homepage-only interactions. No animation CDN or framework required. */
const motionPreference = () => window.matchMedia('(prefers-reduced-motion: reduce)');

export function initHero(hero, slides) {
  if (!hero || !slides.length) return;
  const photos = [...hero.querySelectorAll('[data-hero-photo]')];
  const dots = [...hero.querySelectorAll('[data-hero-dot]')];
  const location = hero.querySelector('[data-hero-location]');
  const category = hero.querySelector('[data-hero-category]');
  const link = hero.querySelector('[data-hero-link]');
  const credit = hero.querySelector('[data-hero-credit]');
  const counter = hero.querySelector('[data-hero-counter]');
  const pause = hero.querySelector('[data-hero-pause]');
  const status = hero.querySelector('[data-hero-status]');
  const progress = hero.querySelector('[data-hero-progress]');
  const preference = motionPreference();
  const duration = 6500;
  let current = 0, timer, userPaused = preference.matches, hovered = false, focused = false, inView = true;
  let touchStart = null;

  function canPlay() {
    return !userPaused && !hovered && !focused && inView && !document.hidden && !preference.matches;
  }
  function schedule() {
    clearTimeout(timer);
    progress.classList.remove('running');
    hero.classList.toggle('motion-paused', !canPlay());
    if (canPlay()) {
      // Restart the visual progress indicator with the same duration as autoplay.
      void progress.offsetWidth;
      progress.classList.add('running');
      timer = setTimeout(() => show(current + 1), duration);
    }
  }
  function updatePause() {
    const stopped = userPaused || preference.matches;
    pause.textContent = stopped ? '▶' : 'Ⅱ';
    pause.setAttribute('aria-label', stopped ? 'Play slideshow' : 'Pause slideshow');
    pause.title = stopped ? 'Play slideshow' : 'Pause slideshow';
    pause.disabled = preference.matches;
  }
  function show(index, manual = false) {
    current = (index + slides.length) % slides.length;
    const slide = slides[current];
    photos.forEach((p, i) => {
      p.classList.toggle('is-active', current === i);
      p.setAttribute('aria-hidden', String(current !== i));
    });
    dots.forEach((dot, i) => {
      dot.classList.toggle('is-active', current === i);
      dot.setAttribute('aria-pressed', String(current === i));
    });
    location.textContent = slide.label;
    category.textContent = slide.d.country + ' · ' + slide.d.theme;
    link.href = '/destinations/' + slide.d.id;
    credit.href = 'https://commons.wikimedia.org/wiki/File:' + encodeURIComponent(slide.d.file);
    credit.textContent = slide.d.credit + ' · ' + slide.d.license;
    counter.textContent = String(current + 1).padStart(2, '0') + ' / ' + String(slides.length).padStart(2, '0');
    if (manual) status.textContent = 'Showing ' + slide.label;
    schedule();
  }

  hero.querySelector('[data-hero-prev]').addEventListener('click', () => show(current - 1, true));
  hero.querySelector('[data-hero-next]').addEventListener('click', () => show(current + 1, true));
  dots.forEach((dot, i) => dot.addEventListener('click', () => show(i, true)));
  pause.addEventListener('click', () => {
    userPaused = !userPaused;
    if (!userPaused) { hovered = false; focused = false; }
    updatePause();
    schedule();
  });
  hero.addEventListener('mouseenter', () => { hovered = true; schedule(); });
  hero.addEventListener('mouseleave', () => { hovered = false; schedule(); });
  hero.addEventListener('focusin', () => { focused = true; schedule(); });
  hero.addEventListener('focusout', e => {
    if (!hero.contains(e.relatedTarget)) { focused = false; schedule(); }
  });
  hero.addEventListener('keydown', e => {
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      show(current + (e.key === 'ArrowRight' ? 1 : -1), true);
    }
  });
  hero.addEventListener('touchstart', e => {
    if (e.target.closest('a,button')) return;
    touchStart = [e.changedTouches[0].clientX, e.changedTouches[0].clientY];
  }, { passive: true });
  hero.addEventListener('touchend', e => {
    if (!touchStart) return;
    const dx = e.changedTouches[0].clientX - touchStart[0];
    const dy = e.changedTouches[0].clientY - touchStart[1];
    touchStart = null;
    if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.5) show(current + (dx < 0 ? 1 : -1), true);
  }, { passive: true });
  hero.addEventListener('touchcancel', () => { touchStart = null; }, { passive: true });
  document.addEventListener('visibilitychange', schedule);
  preference.addEventListener('change', () => {
    if (preference.matches) userPaused = true;
    updatePause();
    schedule();
  });
  if ('IntersectionObserver' in window) {
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      schedule();
    }, { threshold: 0.15 });
    observer.observe(hero);
  }
  updatePause();
  show(0);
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
