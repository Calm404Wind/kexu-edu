'use strict';
// Attribution belongs to this link. Never inherit tags from another visit or tab.
(function () {
  const page = new URL(location.href);
  const clean = new URLSearchParams();
  const tags = new URLSearchParams();
  for (const key of ['class', 'combo']) {
    const value = page.searchParams.get(key);
    if (value && /^[a-z][a-z0-9_-]{0,79}$/i.test(value)) clean.set(key, value);
  }
  for (const key of ['utm_source', 'utm_campaign', 'utm_content']) {
    const value = page.searchParams.get(key)?.trim();
    if (!value || !/^[\u3400-\u9fffA-Za-z0-9 ._-]{1,64}$/.test(value)
        || /(?:[0-9][ ._-]*){10}|^www\.|\.(?:com|cn|net|org|hk|edu)(?:\.|$)/i.test(value)) continue;
    tags.set(key, value);
  }
  window.familyTags = (params) => {
    tags.forEach((value, key) => params.set(key, value));
    return params;
  };
  page.search = familyTags(clean).toString();
  if (page.href !== location.href) history.replaceState(null, '', page.href);

  // The class selector builds links with familyTags. Decorate other static
  // prospectus links once, after the original deferred scripts have run.
  document.addEventListener('DOMContentLoaded', () => {
    for (const link of document.querySelectorAll('a[href^="./"][href*=".html"]')) {
      const target = new URL(link.href);
      if (target.origin !== location.origin) continue;
      familyTags(target.searchParams);
      link.href = './' + target.pathname.split('/').pop() + target.search + target.hash;
    }
    const back = document.getElementById('return');
    if (back?.href) {
      const target = new URL(back.href);
      familyTags(target.searchParams);
      back.href = './index.html' + target.search + target.hash;
    }
  });
})();
