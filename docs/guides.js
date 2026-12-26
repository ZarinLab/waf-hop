const figure = document.querySelector('.architecture');
if (figure) {
  const controls = figure.querySelector('.switch');
  const caption = figure.querySelector('figcaption');
  const allowed = caption.textContent;
  controls.hidden = false;
  for (const button of controls.querySelectorAll('button')) {
    button.addEventListener('click', () => {
      const blocked = button.dataset.verdict === 'blocked';
      figure.classList.toggle('blocked', blocked);
      caption.textContent = blocked
        ? 'In prevent mode a blocking verdict stops this request at NGINX. Neither the gateway nor the application receives it. In detect mode a detection alone does not block traffic.'
        : allowed;
      for (const choice of controls.querySelectorAll('button')) {
        choice.setAttribute('aria-pressed', String(choice === button));
      }
    });
  }
}

if (navigator.clipboard) {
  for (const block of document.querySelectorAll('pre')) {
    const wrapper = document.createElement('div');
    wrapper.className = 'snippet';
    const button = document.createElement('button');
    button.textContent = 'Copy';
    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(block.textContent);
        button.textContent = 'Copied';
      } catch {
        button.textContent = 'Select and copy manually';
      }
      setTimeout(() => { button.textContent = 'Copy'; }, 2500);
    });
    block.before(wrapper);
    wrapper.append(button, block);
  }
}

async function searchGuides() {
  const search = document.querySelector('.search');
  const input = search.querySelector('input');
  const results = search.querySelector('.results');
  const response = await fetch('../search.json');
  const pages = await response.json();
  const links = [];
  for (const [slug, title, summary, sections] of pages) {
    links.push([title, '../' + slug + '/', title + ' ' + summary]);
    for (const [id, section] of sections) {
      links.push([title + ' · ' + section, '../' + slug + '/#' + id, section]);
    }
  }
  function show() {
    const query = input.value.toLowerCase().trim();
    results.hidden = !query;
    results.replaceChildren();
    if (!query) return;
    const words = query.split(/\s+/);
    for (const [label, href, text] of links) {
      if (!words.every(word => text.toLowerCase().includes(word))) continue;
      const link = document.createElement('a');
      link.textContent = label;
      link.href = href;
      link.addEventListener('click', () => { results.hidden = true; });
      results.append(link);
    }
    if (!results.firstChild) results.textContent = 'No matching guides';
  }
  input.addEventListener('input', show);
  input.addEventListener('focus', show);
  search.addEventListener('keydown', event => {
    if (event.key === 'Escape') results.hidden = true;
    if (event.key === 'Enter' && event.target === input) results.querySelector('a')?.click();
  });
  search.addEventListener('focusout', event => {
    if (!search.contains(event.relatedTarget)) results.hidden = true;
  });
  search.hidden = false;
}
searchGuides().catch(() => { /* All guides also have permanent navigation links. */ });
