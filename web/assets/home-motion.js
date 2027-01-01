/** Homepage-only interactions. No animation CDN or framework required. */
const motionPreference = () => window.matchMedia('(prefers-reduced-motion: reduce)');

export function initHero(hero, slides) {
  if (!hero || slides.length < 2) return;
  const layers = [...hero.querySelectorAll('[data-hero-photo]')];
  if (layers.length !== 2) return;
  const destination = hero.querySelector('.hero-destination');
  const location = hero.querySelector('[data-hero-location]');
  const category = hero.querySelector('[data-hero-category]');
  const credit = hero.querySelector('[data-hero-credit]');
  const initialDuration = 2000;
  const duration = 3000;
  const fadeDuration = 2000;
  const nativeFade = typeof layers[0].animate === 'function';
  let front = layers[0], back = layers[1];
  let current = 0, prepared = null, preparing = false, fading = false;
  let stopped = false, captionTimer, fallbackTimer, timer, fade;
  if (nativeFade) hero.classList.add('has-native-fade');

  hero.dataset.slideshow = 'running';
  hero.dataset.slideCount = String(slides.length);
  hero.dataset.slideIndex = '0';

  function updateCaption() {
    const slide = slides[current];
    location.textContent = slide.label;
    category.textContent = slide.d.country + ' · ' + slide.d.theme;
    credit.dataset.photoInfo = slide.asset;
    destination.classList.remove('caption-dissolving');
  }

  async function prepareNext() {
    if (preparing || fading || stopped) return;
    preparing = true;
    prepared = null;
    hero.dataset.nextReady = 'false';
    const img = back.querySelector('img');
    try {
      // Download and decode the next photograph while its layer is hidden.
      // A failed image is skipped without touching the visible photograph.
      for (let offset = 1; offset < slides.length; offset++) {
        const index = (current + offset) % slides.length;
        const path = '/assets/photos/' + encodeURIComponent(slides[index].asset) + '.jpg';
        try {
          img.src = path;
          if (typeof img.decode === 'function') {
            await img.decode();
          } else if (!img.complete) {
            await new Promise((resolve, reject) => {
              img.addEventListener('load', resolve, { once: true });
              img.addEventListener('error', reject, { once: true });
            });
          }
          if (stopped) return;
          if (img.naturalWidth > 0) {
            prepared = index;
            back.dataset.slideAsset = slides[index].asset;
            hero.dataset.nextReady = 'true';
            break;
          }
        } catch {
          if (stopped) return;
        }
      }
    } finally {
      preparing = false;
    }
  }

  function advance() {
    // Do not interrupt a running fade or expose an undecoded image.
    if (stopped || fading) return false;
    if (prepared === null) {
      void prepareNext();
      return false;
    }
    current = prepared;
    prepared = null;
    hero.dataset.nextReady = 'false';
    fading = true;
    const outgoing = front, incoming = back;
    outgoing.classList.remove('is-active', 'is-initial');
    outgoing.classList.add('is-previous');
    incoming.classList.remove('is-previous', 'is-initial');
    incoming.classList.add('is-active', 'is-transitioning');

    function settle() {
      if (stopped) return;
      // Commit the final opacity before releasing the old layer. No visible
      // image ever changes its source, transform or stacking order mid-fade.
      incoming.style.opacity = '1';
      fade?.cancel();
      fade = null;
      incoming.classList.remove('is-transitioning');
      outgoing.style.opacity = '0';
      outgoing.classList.remove('is-previous');
      front = incoming;
      back = outgoing;
      fading = false;
      void prepareNext();
    }

    if (nativeFade) {
      incoming.style.opacity = '0';
      fade = incoming.animate(
        [{ opacity: 0 }, { opacity: 1 }],
        { duration: fadeDuration, easing: 'cubic-bezier(.42,0,.58,1)', fill: 'both' },
      );
      fade.finished.then(settle, () => {});
    } else {
      // CSS fallback uses the same fixed 2-second opacity dissolve.
      incoming.style.opacity = '1';
      fallbackTimer = setTimeout(settle, fadeDuration);
    }
    hero.dataset.slideIndex = String(current);
    clearTimeout(captionTimer);
    destination.classList.add('caption-dissolving');
    captionTimer = setTimeout(updateCaption, fadeDuration / 2);
    return true;
  }

  // Start the first transition after two seconds; subsequent transitions
  // start three seconds apart. If a photo needs longer to decode, retry
  // promptly without interrupting the visible photo or an active dissolve.
  function schedule(delay) {
    timer = window.setTimeout(() => {
      if (stopped) return;
      schedule(advance() ? duration : 150);
    }, delay);
  }
  void prepareNext();
  schedule(initialDuration);
  window.addEventListener('pagehide', e => {
    if (!e.persisted) {
      stopped = true;
      clearTimeout(timer);
      clearTimeout(captionTimer);
      clearTimeout(fallbackTimer);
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
