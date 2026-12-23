const windows = document.querySelector('.windows');
const controls = windows.querySelectorAll('button');
for (const control of controls) {
  control.addEventListener('click', () => {
    for (const button of controls) {
      button.setAttribute('aria-pressed', String(button === control));
      document.getElementById(button.getAttribute('aria-controls')).hidden = button !== control;
    }
  });
}
windows.hidden = false;

if (navigator.clipboard?.writeText) {
  for (const block of document.querySelectorAll('.guide pre, .guide blockquote')) {
    const text = block.textContent;
    const button = document.createElement('button');
    button.className = 'copy';
    button.textContent = 'Copy';
    let timer;
    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(text);
        button.textContent = 'Copied';
      } catch {
        button.textContent = "Selected";
        const range = document.createRange();
        range.selectNodeContents(block);
        range.setEndBefore(button);
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(range);
      }
      clearTimeout(timer);
      timer = setTimeout(() => { button.textContent = 'Copy'; }, 2200);
    });
    block.append(button);
  }
}

const steps = [...document.querySelectorAll('.walkthrough article')];
const links = [...document.querySelectorAll('.step-index a')];
const stepControls = document.querySelector('.step-controls');
const previous = stepControls.querySelector('.previous');
const next = stepControls.querySelector('.next');
let currentStep = 0;

function showStep() {
  const index = steps.findIndex(step => '#' + step.id === location.hash);
  if (index >= 0) currentStep = index;
  steps.forEach((step, i) => {
    step.hidden = i !== currentStep;
    if (step.hidden) links[i].removeAttribute('aria-current');
    else links[i].setAttribute('aria-current', 'step');
  });
  previous.disabled = currentStep === 0;
  next.textContent = currentStep === steps.length - 1 ? 'Finish ↓' : 'Next →';
  stepControls.querySelector('[role="status"]').textContent = 'Step ' + (currentStep + 1) + ' of ' + steps.length;
  if (index >= 0) {
    const heading = steps[index].querySelector('h3');
    heading.tabIndex = -1;
    heading.focus({preventScroll: true});
    steps[index].scrollIntoView();
  }
}

previous.addEventListener('click', () => { location.hash = steps[currentStep - 1].id; });
next.addEventListener('click', () => { location.hash = steps[currentStep + 1]?.id ?? 'navigation'; });
stepControls.hidden = false;
window.addEventListener('hashchange', showStep);
showStep();

const zoom = document.querySelector('.zoom');
if (zoom.showModal) {
  const viewport = zoom.querySelector('div');
  for (const screenshot of document.querySelectorAll('.walkthrough article > a')) {
    screenshot.setAttribute('aria-haspopup', 'dialog');
    screenshot.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      viewport.replaceChildren(screenshot.querySelector('img').cloneNode());
      zoom.showModal();
      viewport.scrollTo(0, 0);
    });
  }
  zoom.addEventListener('click', event => {
    if (event.target === zoom) zoom.close();
  });
}
