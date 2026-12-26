const selector = document.querySelector('.switch');
const modes = selector.querySelectorAll('button');
function showMode(selected) {
  for (const mode of modes) {
    const active = mode === selected;
    mode.setAttribute('aria-pressed', String(active));
    document.getElementById(mode.getAttribute('aria-controls')).hidden = !active;
  }
}
for (const mode of modes) mode.addEventListener('click', () => showMode(mode));
showMode(modes[0]);
selector.hidden = false;

const copy = document.getElementById('copy');
if (navigator.clipboard) {
  copy.hidden = false;
  const command = document.querySelector('pre code');
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(command.textContent);
      copy.textContent = 'Copied';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(command);
      window.getSelection().removeAllRanges();
      window.getSelection().addRange(range);
      copy.textContent = 'Select and copy';
    }
    setTimeout(() => { copy.textContent = 'Copy command'; }, 2500);
  });
}

function showNotice() {
  if (location.hash === '#notices') document.getElementById('notices').open = true;
}
window.addEventListener('hashchange', showNotice);
showNotice();
