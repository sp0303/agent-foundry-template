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
  var waitingTimer = null;
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (form.method !== "post") { return; }
    var button = event.submitter || form.querySelector("button:not([type=button])");
    if (!button) { return; }
    window.setTimeout(function () {
      button.setAttribute("data-label", button.textContent);
      var label = form.getAttribute("data-sending") || sendingText;
      if (label) { button.textContent = label; }
      var still = form.querySelector("[data-waiting]");
      if (still) {
        waitingTimer = window.setTimeout(function () {
          still.textContent = form.getAttribute("data-still");
        }, 10000);
      }
      each("form button:not([type=button])", function (other) {
        if (other.form === form) { other.disabled = true; }
      });
    }, 0);
  });
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) { return; }
    window.clearTimeout(waitingTimer);
    each("[data-waiting]", function (still) { still.textContent = ""; });
    each("button[disabled]", function (button) {
      button.disabled = false;
      var label = button.getAttribute("data-label");
      if (label) { button.textContent = label; }
    });
  });

  // How long the message is, said only near the limit. Nothing is ever cut.
  each("textarea[data-limit]", function (area) {
    var out = area.parentNode.querySelector("[data-counter]");
    var limit = Number(area.getAttribute("data-limit"));
    var show = function () {
      var length = Array.from(area.value.trim()).length;
      var text = length > limit - 200 ? area.getAttribute("data-count")
        .replace("{length}", length).replace("{limit}", limit) : "";
      if (out.textContent !== text) { out.textContent = text; }
    };
    area.addEventListener("input", show);
    show();
  });

  var pasteLink = document.querySelector("[data-paste-link]");
  var pasteProject = document.getElementById("f-project");
  if (pasteLink && pasteProject) {
    var follow = function () {
      var id = pasteProject.value;
      pasteLink.parentNode.hidden = id === "new";
      if (id === "new") { return; }
      pasteLink.href = pasteLink.getAttribute("data-href").replace("/0/", "/" + id + "/");
      pasteLink.textContent = pasteLink.getAttribute("data-text")
        .replace("{project}", pasteProject.options[pasteProject.selectedIndex].textContent);
    };
    pasteProject.addEventListener("change", follow);
    follow();
  }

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
  each("[data-show]", function (button) {
    var input = document.getElementById(button.getAttribute("data-show"));
    var showText = button.textContent;
    button.hidden = false;
    button.addEventListener("click", function () {
      var hidden = input.type === "password";
      input.type = hidden ? "text" : "password";
      button.textContent = hidden ? button.getAttribute("data-hide-text") : showText;
    });
  });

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
