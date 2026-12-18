// Keep the primary navigation and all release links usable without JavaScript.
const platform = navigator.userAgentData?.platform || navigator.platform || '';
const desktopMac = /Mac/i.test(platform) && navigator.maxTouchPoints < 2;
const system = desktopMac ? 'mac' : /Win/i.test(platform) ? 'windows' : null;
if (system && !/Android|iPhone|iPad/i.test(navigator.userAgent)) {
  const primary = document.querySelector('#primary');
  const kit = document.querySelector('#' + system + ' .button');
  primary.href = kit.href;
  primary.querySelector('span').textContent = kit.textContent.trim();
}

function openHelp() {
  if (location.hash === '#mac-help') document.querySelector('#mac-help').open = true;
}
window.addEventListener('hashchange', openHelp);
openHelp();

const promptLine = document.querySelector('#line');
promptLine.textContent = promptLine.textContent.replace(/\s+/g, ' ').trim();
const copyButton = document.querySelector('#copy-line');
copyButton.hidden = false;
const label = copyButton.querySelector('span');
label.setAttribute('aria-live', 'polite');
// The Vercel address also works before the custom DNS record propagates.
if (location.hostname === 'beatles-setup.vercel.app') {
  promptLine.textContent = promptLine.textContent.replace('beatles.boland.co', location.hostname);
}
let reset;
copyButton.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(promptLine.textContent);
    label.textContent = 'Copied!';
  } catch {
    const range = document.createRange();
    range.selectNodeContents(promptLine);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    label.textContent = 'Copy selected text';
  }
  clearTimeout(reset);
  reset = setTimeout(() => {
    label.textContent = 'Copy prompt';
  }, 3500);
});
