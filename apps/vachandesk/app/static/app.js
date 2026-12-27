/* Extras only: every page works without this. Text comes from data- attributes. */
(function () {
  "use strict";

  function each(selector, fn) {
    Array.prototype.forEach.call(document.querySelectorAll(selector), fn);
  }

  // Put focus on the message or the first wrong field.
  var target = document.querySelector("[autofocus]");
  if (target) { target.focus(); }

  // One press only. Disabled after the form data has been collected.
  var sendingText = document.body.getAttribute("data-sending");
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.method !== "post") { return; }
    var button = event.submitter || form.querySelector("button:not([type=button])");
    if (!button) { return; }
    window.setTimeout(function () {
      button.setAttribute("data-label", button.textContent);
      if (sendingText) { button.textContent = sendingText; }
      each("form button:not([type=button])", function (other) {
        if (other.form === form) { other.disabled = true; }
      });
    }, 0);
  });
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) { return; }
    each("button[disabled]", function (button) {
      button.disabled = false;
      var label = button.getAttribute("data-label");
      if (label) { button.textContent = label; }
    });
  });

  function copy(text, button) {
    if (!navigator.clipboard) { return; }
    navigator.clipboard.writeText(text).then(function () {
      button.textContent = button.getAttribute("data-copied");
    });
  }
  each("[data-copy], [data-copy-text]", function (button) {
    if (!navigator.clipboard) { return; }  // plain HTTP: the read-only field still works
    button.hidden = false;
    button.addEventListener("click", function () {
      var id = button.getAttribute("data-copy");
      copy(id ? document.getElementById(id).value : button.getAttribute("data-copy-text"), button);
    });
  });
  each("[data-select]", function (input) {
    input.addEventListener("focus", function () { input.select(); });
  });
  each("[data-print]", function (button) {
    button.hidden = false;
    button.addEventListener("click", function () { window.print(); });
  });

  // Google Identity Services sign-in button.
  var gBox = document.querySelector("[data-google-signin]");
  if (gBox) {
    var gForm = document.getElementById(gBox.getAttribute("data-form"));
    var gBlocked = document.getElementById("g-blocked");
    var gReady = gBox.getAttribute("data-ready");
    var gCodeInput = gBox.getAttribute("data-code-input");
    var gAuto = gBox.getAttribute("data-auto-submit") === "1";
    var gDone = false;

    function showBlocked() {
      if (!gDone && gBlocked) { gBlocked.hidden = false; }
    }

    function onGoogleCredential(response) {
      if (!gForm || !response || !response.credential) { return; }
      var cred = gForm.querySelector('input[name="credential"]');
      if (cred) { cred.value = response.credential; }
      if (gCodeInput) {
        var visibleCode = document.getElementById(gCodeInput);
        var hiddenCode = gForm.querySelector('input[name="code"]');
        if (visibleCode && hiddenCode) { hiddenCode.value = visibleCode.value; }
      }
      if (gAuto) {
        gForm.submit();
      } else if (gReady) {
        var readyEl = document.getElementById(gReady);
        if (readyEl) { readyEl.hidden = false; }
      }
    }

    function startGoogle() {
      if (gDone || !window.google || !window.google.accounts || !window.google.accounts.id) {
        return false;
      }
      gDone = true;
      window.google.accounts.id.initialize({
        client_id: gBox.getAttribute("data-client-id"),
        nonce: gBox.getAttribute("data-nonce"),
        callback: onGoogleCredential,
        auto_select: false
      });
      window.google.accounts.id.renderButton(gBox, {
        theme: "outline",
        size: "large",
        width: 280
      });
      return true;
    }

    var gScript = document.querySelector('script[src*="accounts.google.com/gsi/client"]');
    if (gScript) {
      gScript.addEventListener("load", startGoogle);
      gScript.addEventListener("error", showBlocked);
    }
    if (!startGoogle()) {
      window.setTimeout(function () {
        if (!startGoogle()) { showBlocked(); }
      }, 4000);
    }
  }

  each("a[data-nudge]", function (link) {
    link.addEventListener("click", function () {
      var body = new URLSearchParams();
      body.set("csrf", link.getAttribute("data-csrf"));
      navigator.sendBeacon(link.getAttribute("data-nudge"), body);
      var done = link.getAttribute("data-nudged");
      if (done) { link.textContent = done; }
    });
  });

  // "New total" preview, in whole paise.
  function paise(text) {
    var match = /^([0-9]+)(?:\.([0-9]{1,2}))?$/.exec(text.replace(/[ ,\u20b9\u00a0]/g, ""));
    if (!match) { return null; }
    return Number(match[1]) * 100 + Number(((match[2] || "") + "00").slice(0, 2));
  }
  function rupees(value) {
    var rest = value % 100;
    var whole = String((value - rest) / 100);
    var head = whole.slice(0, -3);
    var tail = whole.slice(-3);
    if (head) { tail = head.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + tail; }
    return "\u20b9" + tail + (rest ? "." + (rest < 10 ? "0" : "") + rest : "");
  }
  var price = document.querySelector("[data-preview]");
  var line = document.querySelector(".preview");
  var project = document.getElementById("f-project");
  if (price && line && project) {
    var show = function () {
      var option = project.options[project.selectedIndex];
      var free = document.getElementById("f-no_charge");
      var total = option && option.getAttribute("data-total");
      var amount = paise(price.value);
      line.textContent = total && amount !== null && !(free && free.checked)
        ? line.getAttribute("data-text").replace("{total}", rupees(Number(total) + amount))
        : "";
    };
    price.addEventListener("blur", show);
    project.addEventListener("change", show);
  }
})();
