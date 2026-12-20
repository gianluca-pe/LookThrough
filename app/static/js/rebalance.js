/* The ordinary POST remains authoritative, including with JavaScript off. */
(function () {
  'use strict';
  const form = document.querySelector('.sim-form');
  if (!form) return;
  const message = document.getElementById('sim-message');
  const preview = document.getElementById('simulation-result');
  form.addEventListener('change', function (event) {
    if (event.target.value === 'custom') document.getElementById('custom-move').open = true;
  });
  form.addEventListener('input', function () {
    if (preview) message.textContent = 'Inputs changed. Preview again to update the results below.';
  });
})();
