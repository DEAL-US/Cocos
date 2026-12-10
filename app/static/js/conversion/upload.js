// Sends the forms marked with data-upload in the background, showing how the upload goes. Leaving
// the page cancels an upload, so the browser asks first. Without JS, the forms are sent as usual.
document.addEventListener('DOMContentLoaded', function () {
  document.querySelectorAll('form[data-upload]').forEach(function (form) {
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      upload(form);
    });
  });

  function upload(form) {
    const button = form.querySelector('button[type="submit"]');
    const panel = progressPanel(form);
    const request = new XMLHttpRequest();
    const started = Date.now();

    function keepPage(event) {
      event.preventDefault();
      event.returnValue = '';  // older browsers need it to ask
    }

    function finish(error) {
      window.removeEventListener('beforeunload', keepPage);
      button.disabled = false;
      panel.bar.classList.add('hidden');
      panel.text.textContent = '';
      panel.hint.classList.add('hidden');
      showError(error);
    }

    request.upload.addEventListener('progress', function (event) {
      if (!event.lengthComputable) {
        return;
      }
      panel.bar.value = Math.round(100 * event.loaded / event.total);
      if (event.loaded === event.total) {
        panel.text.textContent = 'Upload complete. Cocos is saving the file…';
        panel.bar.removeAttribute('value');  // indeterminate
        return;
      }
      const seconds = (Date.now() - started) / 1000;
      const speed = event.loaded / seconds;
      const left = speed ? (event.total - event.loaded) / speed : Infinity;
      panel.text.textContent = `Uploading ${panel.bar.value}% · ${size(event.loaded)} of ${size(event.total)}`
        + (seconds > 3 && isFinite(left) ? ` · ${duration(left)} left` : '');
    });

    request.addEventListener('load', function () {
      let data = {};
      try {
        data = JSON.parse(request.responseText);
      } catch (error) {
        // Not an answer of Cocos, e.g. a proxy that rejected or timed out the request
      }
      if (request.status === 200 && data.redirect) {
        window.removeEventListener('beforeunload', keepPage);
        window.location.href = data.redirect;
      } else if (data.error) {
        finish(data.error);
      } else if (request.status === 413) {
        finish('The file is too large for this server.');
      } else {
        finish(`The upload could not be completed (error ${request.status}). Please try again.`);
      }
    });

    request.addEventListener('error', function () {
      finish('The upload was interrupted. Check your connection and try again.');
    });

    button.disabled = true;
    document.querySelectorAll('[data-upload-error]').forEach(function (alert) { alert.remove(); });
    panel.bar.value = 0;
    panel.bar.classList.remove('hidden');
    panel.hint.classList.remove('hidden');
    panel.text.textContent = 'Uploading…';
    window.addEventListener('beforeunload', keepPage);

    request.open('POST', form.action);
    request.setRequestHeader('Accept', 'application/json');
    request.send(new FormData(form));
  }

  function showError(text) {
    const alert = document.getElementById('error-alert').content.firstElementChild.cloneNode(true);
    alert.dataset.uploadError = '';
    alert.querySelector('span').textContent = text;
    const messages = document.getElementById('messages');
    messages.prepend(alert);
    messages.classList.remove('hidden');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  // The progress bar, its text and the hint of `form`, created below its button the first time
  function progressPanel(form) {
    let panel = form.querySelector('[data-upload-progress]');
    if (!panel) {
      panel = document.createElement('div');
      panel.dataset.uploadProgress = '';
      panel.className = 'space-y-2';
      panel.innerHTML = '<progress class="progress progress-primary w-full hidden" max="100"></progress>'
        + '<p class="text-sm" aria-live="polite"></p>'
        + '<div class="alert alert-warning alert-soft border border-warning/30 items-center gap-3 hidden">'
        + '<i class="bi bi-exclamation-triangle-fill text-lg"></i>'
        + '<span><strong>Keep this tab open until the upload finishes.</strong> Leaving the page will cancel the upload. '
        + 'You can use Cocos in another tab meanwhile.</span></div>';
      form.appendChild(panel);
    }
    const [bar, text, hint] = panel.children;
    return { bar, text, hint };
  }

  function size(bytes) {
    const units = ['B', 'KB', 'MB', 'GB'];
    let unit = 0;
    while (bytes >= 1024 && unit < units.length - 1) {
      bytes /= 1024;
      unit += 1;
    }
    return `${bytes.toFixed(unit < 2 ? 0 : 1)} ${units[unit]}`;
  }

  function duration(seconds) {
    if (seconds < 60) {
      return `${Math.ceil(seconds)} s`;
    }
    const minutes = Math.ceil(seconds / 60);
    return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  }
});
