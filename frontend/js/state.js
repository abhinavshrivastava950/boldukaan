const prefs = {
  get(key, fallback) {
    try {
      return localStorage.getItem(`boldukaan.${key}`) ?? fallback;
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(`boldukaan.${key}`, value);
    } catch {
      /* private mode: the setting just isn't remembered */
    }
  },
};

export { prefs };

export const ui = {
  state: null,
  config: null,
  lang: prefs.get('lang', 'hi-IN') === 'en-IN' ? 'en-IN' : 'hi-IN',
  busy: false,
};
