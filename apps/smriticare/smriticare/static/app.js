/* Small improvements. Every form works without this file. */
(function () {
  'use strict';
  document.documentElement.classList.add('js');

  function all(selector, root) { return Array.prototype.slice.call((root || document).querySelectorAll(selector)); }

  all('[data-print]').forEach(function (button) {
    button.addEventListener('click', function () { window.print(); });
  });

  /* Copy, or select the text where the clipboard is not available (plain HTTP). */
  all('[data-copy]').forEach(function (button) {
    button.addEventListener('click', function () {
      var source = document.getElementById(button.getAttribute('data-copy'));
      var status = document.getElementById(source.id + '-status');
      var isBox = source.tagName === 'TEXTAREA';
      function select() {
        if (isBox) {
          source.focus();
          source.select();
        } else {
          var range = document.createRange();
          range.selectNodeContents(source);
          window.getSelection().removeAllRanges();
          window.getSelection().addRange(range);
        }
        status.textContent = button.getAttribute('data-selected');
      }
      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(isBox ? source.value : source.textContent.trim()).then(function () {
          status.textContent = button.getAttribute('data-copied');
        }, select);
      } else {
        select();
      }
    });
  });

  all('[data-show]').forEach(function (box) {
    box.addEventListener('change', function () {
      document.getElementById(box.getAttribute('data-show')).type = box.checked ? 'text' : 'password';
    });
  });

  /* Steppers and "units per day" filled from them. */
  function number(value) { var n = parseFloat(value); return isFinite(n) && n > 0 ? n : 0; }
  function round(n) { return String(Math.round(n * 1000) / 1000); }
  document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-step]');
    if (!button) { return; }
    var input = document.getElementById(button.getAttribute('data-for'));
    input.value = round(Math.max(0, number(input.value) + parseFloat(button.getAttribute('data-step'))));
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  document.addEventListener('input', function (event) {
    if (!event.target.matches('[data-slot]')) { return; }
    var group = event.target.closest('[data-dose]');
    var units = group && group.querySelector('input[name$="units"]');
    if (!units) { return; }
    var total = all('[data-slot]', group).reduce(function (sum, input) { return sum + number(input.value); }, 0);
    units.value = total ? round(total) : '';
  });

  /* Typing a dose in a wrap-up row says it changed. The server asks if this did not happen. */
  document.addEventListener('input', function (event) {
    var row = event.target.closest('.med-choice');
    if (!row || !event.target.closest('[data-dose]')) { return; }
    var picked = row.querySelector('input[type=radio]:checked');
    if (!picked || picked.value === 'same') { row.querySelector('input[value=changed]').checked = true; }
  });

  /* "Add another" copies the last row under the next number. The server reads up to 20. */
  all('[data-add]').forEach(function (button) {
    button.addEventListener('click', function () {
      var name = button.getAttribute('data-add');
      var box = document.querySelector('[data-rows="' + name + '"]');
      var rows = all('[data-row]', box);
      if (rows.length >= 20) { return; }
      var copy = rows[rows.length - 1].cloneNode(true);
      var pattern = new RegExp('(^|-)' + name + '-\\d+-');
      all('*', copy).forEach(function (element) {
        ['name', 'id', 'for', 'data-for', 'aria-describedby'].forEach(function (attribute) {
          var value = element.getAttribute(attribute);
          if (value) { element.setAttribute(attribute, value.replace(pattern, '$1' + name + '-' + rows.length + '-')); }
        });
      });
      all('input, textarea', copy).forEach(function (input) {
        if (input.getAttribute('list') !== 'members') { input.value = ''; }
      });
      all('.field-error', copy).forEach(function (element) { element.remove(); });
      var title = copy.querySelector('legend, summary');
      title.textContent = title.textContent.replace(/\d+/, rows.length + 1);
      if (copy.tagName === 'DETAILS') { copy.open = true; }
      box.appendChild(copy);
      copy.querySelector('input').focus();
      if (rows.length + 1 >= 20) { button.hidden = true; }
    });
  });

  /* The photo picker shows what was chosen before it is sent. */
  all('[data-picker]').forEach(function (picker) {
    var inputs = all('input[type=file]', picker);
    inputs.forEach(function (input) {
      input.addEventListener('change', function () {
        if (!input.files.length) { return; }
        /* A camera photo and a file are both kept. */
        picker.querySelector('[data-chosen]').textContent = inputs.filter(function (one) { return one.files.length; })
          .map(function (one) { return one.files[0].name; }).join(', ');
        picker.classList.add('chosen-one');
      });
    });
  });

  all('form[data-sending]').forEach(function (form) {
    var status = form.querySelector('[data-sending-status]');
    var button = form.querySelector('button[type=submit]');
    form.addEventListener('submit', function (event) {
      if (navigator.onLine === false && form.getAttribute('data-failed')) {
        event.preventDefault();
        status.textContent = form.getAttribute('data-failed');
        return;
      }
      status.textContent = form.getAttribute('data-sending');
      button.disabled = true;
    });
    window.addEventListener('pageshow', function () { button.disabled = false; });
  });

  /* Reading a slip: say so at once, and after ten seconds that it is still going. */
  all('form[data-reading]').forEach(function (form) {
    var button = form.querySelector('button[type=submit]');
    var note = form.querySelector('[data-still]');
    var label = button.textContent;
    var first = note.textContent;
    var timer;
    form.addEventListener('submit', function () {
      button.disabled = true;
      button.textContent = form.getAttribute('data-reading');
      note.hidden = false;
      note.focus();
      timer = window.setTimeout(function () { note.textContent = note.getAttribute('data-still'); }, 10000);
    });
    window.addEventListener('pageshow', function () {
      window.clearTimeout(timer);
      button.disabled = false;
      button.textContent = label;
      note.textContent = first;
      note.hidden = true;
    });
  });

  /* The confirm screen: one press of Save, a bigger photo, and no tick without a name. */
  all('form[data-once]').forEach(function (form) {
    var button = form.querySelector('button[type=submit]');
    form.addEventListener('submit', function () {
      window.setTimeout(function () { button.disabled = true; }, 0);
    });
    window.addEventListener('pageshow', function () { button.disabled = false; });
  });
  all('[data-zoom]').forEach(function (button) {
    button.addEventListener('click', function () {
      var bigger = button.closest('.slip-photo').classList.toggle('bigger');
      button.setAttribute('aria-pressed', String(bigger));
    });
  });
  all('[data-needs]').forEach(function (box) {
    var name = document.getElementById(box.getAttribute('data-needs'));
    function update() {
      box.disabled = !name.value.trim();
      if (box.disabled) { box.checked = false; }
    }
    name.addEventListener('input', update);
    update();
  });

  /* A known doctor hides the new-name box and fills specialty and place. */
  all('[data-doctor]').forEach(function (select) {
    var box = document.querySelector('[data-new-doctor]');
    function update(fill) {
      var option = select.options[select.selectedIndex];
      box.hidden = select.value !== 'new' && !box.querySelector('.has-error');
      all('input', box).forEach(function (input) { input.disabled = box.hidden; });
      if (!fill || select.value === 'new') { return; }
      ['specialty', 'place'].forEach(function (name) {
        var input = document.getElementById('f-' + name);
        if (input && !input.value) { input.value = option.getAttribute('data-' + name); }
      });
    }
    select.addEventListener('change', function () { update(true); });
    update(false);
  });

  function openTarget() {
    var target = location.hash && document.getElementById(location.hash.slice(1));
    if (target && target.tagName === 'DETAILS') { target.open = true; }
  }
  window.addEventListener('hashchange', openTarget);
  openTarget();

  var summary = document.querySelector('.summary');
  if (summary) {
    summary.focus();
    summary.addEventListener('click', function (event) {
      var link = event.target.closest('a');
      var target = link && document.getElementById(link.getAttribute('href').slice(1));
      if (target) {
        var details = target.closest('details');
        if (details) { details.open = true; }
      }
    });
  }

  /* Google Identity Services button: posts the ID token in a normal form. */
  function initGoogleButtons() {
    var nodes = all('[data-google-button]');
    if (!nodes.length || !window.google || !window.google.accounts || !window.google.accounts.id) {
      return;
    }
    nodes.forEach(function (node) {
      var clientId = node.getAttribute('data-client-id');
      var nonce = node.getAttribute('data-nonce');
      var formId = node.getAttribute('data-form');
      var submit = node.getAttribute('data-submit') !== '0';
      if (!clientId || !nonce || !formId) { return; }
      window.google.accounts.id.initialize({
        client_id: clientId,
        nonce: nonce,
        ux_mode: 'popup',
        callback: function (response) {
          var form = document.getElementById(formId);
          var input = form && form.querySelector('input[name="credential"]');
          if (!form || !input || !response || !response.credential) { return; }
          input.value = response.credential;
          if (submit) {
            form.submit();
          } else {
            var status = node.getAttribute('data-ready-text') || 'Google account confirmed.';
            var label = form.querySelector('[data-google-status]');
            if (label) { label.textContent = status; }
            var btn = form.querySelector('button[type=submit]');
            if (btn) { btn.disabled = false; }
          }
        }
      });
      window.google.accounts.id.renderButton(node, {
        theme: 'outline',
        size: 'large',
        width: Math.min(320, Math.max(220, node.clientWidth || 280))
      });
    });
  }
  window.addEventListener('load', initGoogleButtons);
}());
