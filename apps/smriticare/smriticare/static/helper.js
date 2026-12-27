/* Assistant chat, photo upload, confirmation cards and speech playback.
   Everything the model says is written with textContent only. */
(function () {
  "use strict";

  var root = document.getElementById("helper-app");
  if (!root) { return; }

  var csrf = root.getAttribute("data-csrf") || "";
  var agreeUrl = root.getAttribute("data-agree-url");
  var sayUrl = root.getAttribute("data-say-url");
  var confirmUrl = root.getAttribute("data-confirm-url");
  var speakUrl = root.getAttribute("data-speak-url");
  var clearUrl = root.getAttribute("data-clear-url");

  function tr(key, fallback) {
    return root.getAttribute("data-t-" + key) || fallback || "";
  }

  function fmt(template, name, value) {
    return String(template).replace("{" + name + "}", String(value));
  }

  function plainText(value) {
    var s = String(value === undefined || value === null ? "" : value);
    s = s.replace(/^#{1,6}\s+/gm, "");
    s = s.replace(/^(\s*)\*\s+/gm, "$1- ");
    s = s.replace(/\*\*([^\s*](?:.*?[^\s*])?)\*\*/g, "$1");
    s = s.replace(/__([^\s_](?:.*?[^\s_])?)__/g, "$1");
    s = s.replace(/(^|[^*])\*([^\s*](?:[^*\n]*?[^\s*])?)\*(?!\*)/g, "$1$2");
    s = s.replace(/`([^`\n]+)`/g, "$1");
    s = s.replace(/\*\*/g, "");
    return s;
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined && text !== null) { node.textContent = String(text); }
    return node;
  }

  var leftEl = document.getElementById("helper-left");
  var talkBtn = document.getElementById("helper-talk");
  var logEl = document.getElementById("helper-log");
  var formEl = document.getElementById("helper-form");
  var inputEl = document.getElementById("helper-input");
  var sendBtn = document.getElementById("helper-send");
  var sendLabel = sendBtn ? sendBtn.textContent : "";
  var photoInput = document.getElementById("helper-photo");
  var photoNameEl = document.getElementById("helper-photo-name");
  var photoClearBtn = document.getElementById("helper-photo-clear");
  var clearBtn = document.getElementById("helper-clear");
  var agreeBtn = document.getElementById("helper-agree");
  var noticeErr = document.getElementById("helper-notice-error");

  function setVoiceLeft(seconds) {
    var num = Math.max(0, Math.floor(Number(seconds) || 0));
    root.setAttribute("data-voice-left", String(num));
    if (leftEl) {
      leftEl.textContent = num > 0
        ? fmt(tr("voice-left", "{seconds} s left"), "seconds", num)
        : tr("voice-none", "No voice time left");
    }
    if (talkBtn && root.getAttribute("data-acting") !== "1") {
      talkBtn.disabled = num <= 0;
    }
  }

  function removeEmpty() {
    var empty = document.getElementById("helper-empty");
    if (empty && empty.parentNode) { empty.parentNode.removeChild(empty); }
  }

  function scrollToEnd() {
    if (!logEl) { return; }
    var last = logEl.lastElementChild;
    if (last && typeof last.scrollIntoView === "function") {
      last.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }

  function updateCardState(cardId, stateText) {
    if (!cardId || !logEl) { return; }
    var cards = logEl.querySelectorAll('.helper-card[data-card-id]');
    Array.prototype.forEach.call(cards, function (card) {
      if (card.getAttribute("data-card-id") !== cardId) { return; }
      var actions = card.querySelector(".helper-card-actions");
      if (actions && actions.parentNode) { actions.parentNode.removeChild(actions); }
      var existing = card.querySelector(".helper-card-state");
      if (existing) {
        existing.textContent = stateText;
      } else {
        card.appendChild(el("p", "quiet helper-card-state", stateText));
      }
    });
  }

  function buildCard(item) {
    var card = el("section", "helper-card");
    card.setAttribute("data-card-id", item.id || "");
    card.setAttribute("data-state", item.state || "open");
    card.appendChild(el("h2", "", item.title || tr("card-title", "Check this change")));
    if (item.target) {
      card.appendChild(el("p", "helper-target", item.target));
    }

    if (Array.isArray(item.fields) && item.fields.length) {
      var fdl = el("dl", "helper-changes");
      item.fields.forEach(function (row) {
        var fwrap = el("div", "helper-change");
        fwrap.appendChild(el("dt", "", row[0] || ""));
        var fdd = el("dd", "");
        var oldVal = row[1] || tr("card-empty", "(empty)");
        var newVal = row[2] || tr("card-empty", "(empty)");
        if (row[3]) {
          fdd.appendChild(el("span", "helper-old", tr("card-was", "Was") + ": " + oldVal));
          fdd.appendChild(el("span", "helper-new", tr("card-now", "Will be") + ": " + newVal));
        } else {
          fdd.appendChild(el("span", "helper-same", newVal));
        }
        fwrap.appendChild(fdd);
        fdl.appendChild(fwrap);
      });
      card.appendChild(fdl);
    } else if (Array.isArray(item.changes) && item.changes.length) {
      var dl = el("dl", "helper-changes");
      item.changes.forEach(function (row) {
        var wrap = el("div", "helper-change");
        wrap.appendChild(el("dt", "", row[0] || ""));
        var dd = el("dd", "");
        var oldVal = row[1] || tr("card-empty", "(empty)");
        var newVal = row[2] || tr("card-empty", "(empty)");
        dd.appendChild(el("span", "helper-old", tr("card-was", "Was") + ": " + oldVal));
        dd.appendChild(el("span", "helper-new", tr("card-now", "Will be") + ": " + newVal));
        wrap.appendChild(dd);
        dl.appendChild(wrap);
      });
      card.appendChild(dl);
    }

    if ((item.state || "open") === "open") {
      var actions = el("div", "helper-card-actions");
      var yesBtn = el("button", "btn btn--primary", item.button || tr("card-yes", "Yes"));
      yesBtn.type = "button";
      yesBtn.setAttribute("data-card-answer", "yes");
      yesBtn.setAttribute("data-card-id", item.id || "");
      var noBtn = el("button", "btn", tr("card-no", "No"));
      noBtn.type = "button";
      noBtn.setAttribute("data-card-answer", "no");
      noBtn.setAttribute("data-card-id", item.id || "");
      if (root.getAttribute("data-acting") === "1") {
        yesBtn.disabled = true;
        noBtn.disabled = true;
      }
      actions.appendChild(yesBtn);
      actions.appendChild(noBtn);
      card.appendChild(actions);
    } else {
      card.appendChild(el("p", "quiet helper-card-state", tr("card-gone", "No longer valid.")));
    }
    return card;
  }

  function appendItem(item) {
    if (!logEl || !item) { return; }
    removeEmpty();
    var kind = item.kind;
    if (kind === "you") {
      var you = el("article", "helper-msg helper-msg--you");
      you.appendChild(el("span", "who", tr("you", "You")));
      you.appendChild(el("p", "pre", item.text || ""));
      logEl.appendChild(you);
    } else if (kind === "text") {
      var msg = el("article", "helper-msg helper-msg--assistant");
      msg.appendChild(el("span", "who", tr("assistant", "Assistant")));
      msg.appendChild(el("p", "pre", plainText(item.text || "")));
      if (item.n !== undefined && item.n !== null) {
        var btn = el("button", "btn btn--small helper-speak", tr("listen", "Listen"));
        btn.type = "button";
        btn.setAttribute("data-speak", String(item.n));
        msg.appendChild(btn);
      }
      logEl.appendChild(msg);
    } else if (kind === "done") {
      var done = el("div", "helper-msg helper-msg--done");
      done.setAttribute("role", "status");
      done.appendChild(el("span", "who", tr("done", "Done")));
      done.appendChild(el("p", "", item.text || ""));
      logEl.appendChild(done);
      if (item.card_id) { updateCardState(item.card_id, item.text || ""); }
    } else if (kind === "error") {
      var err = el("div", "helper-msg helper-msg--error");
      err.setAttribute("role", "alert");
      err.appendChild(el("span", "who", tr("error", "Problem")));
      err.appendChild(el("p", "", item.text || ""));
      logEl.appendChild(err);
      if (item.card_id) { updateCardState(item.card_id, item.text || ""); }
    } else if (kind === "card") {
      logEl.appendChild(buildCard(item));
    }
  }

  function appendItems(items) {
    if (!Array.isArray(items) || !items.length) { return; }
    items.forEach(appendItem);
    scrollToEnd();
  }

  function postForm(url, formData) {
    formData.set("csrf", csrf);
    return fetch(url, {
      method: "POST",
      body: formData,
      credentials: "same-origin",
    });
  }

  // Agreement notice button
  if (agreeBtn) {
    agreeBtn.addEventListener("click", function () {
      agreeBtn.disabled = true;
      var fd = new FormData();
      postForm(agreeUrl, fd)
        .then(function (res) {
          if (!res.ok) { throw new Error("agree failed"); }
          window.location.reload();
        })
        .catch(function () {
          agreeBtn.disabled = false;
          if (noticeErr) {
            noticeErr.textContent = tr("err-network", "Could not reach the assistant.");
            noticeErr.hidden = false;
          }
        });
    });
  }

  // Photo picker preview
  if (photoInput && photoNameEl && photoClearBtn) {
    photoInput.addEventListener("change", function () {
      var file = photoInput.files && photoInput.files[0];
      if (file) {
        photoNameEl.textContent = fmt(tr("photo-selected", "Photo: {name}"), "name", file.name);
        photoNameEl.hidden = false;
        photoClearBtn.hidden = false;
      } else {
        photoNameEl.textContent = "";
        photoNameEl.hidden = true;
        photoClearBtn.hidden = true;
      }
    });
    photoClearBtn.addEventListener("click", function () {
      photoInput.value = "";
      photoNameEl.textContent = "";
      photoNameEl.hidden = true;
      photoClearBtn.hidden = true;
    });
  }

  // Send message form
  var sending = false;
  if (formEl && inputEl) {
    inputEl.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        if (typeof formEl.requestSubmit === "function") {
          formEl.requestSubmit();
        } else {
          formEl.dispatchEvent(new Event("submit", { cancelable: true }));
        }
      }
    });

    formEl.addEventListener("submit", function (event) {
      event.preventDefault();
      event.stopPropagation();
      if (sending) { return; }
      var text = inputEl.value.trim();
      var hasPhoto = photoInput && photoInput.files && photoInput.files.length > 0;
      if (!text && !hasPhoto) { return; }

      sending = true;
      if (sendBtn) { sendBtn.disabled = true; }
      var fd = new FormData();
      fd.set("text", text);
      if (hasPhoto) { fd.set("photo", photoInput.files[0]); }

      postForm(sayUrl, fd)
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (data.left !== undefined) { setVoiceLeft(data.left); }
          appendItems(data.items || []);
          inputEl.value = "";
          if (photoInput) { photoInput.value = ""; }
          if (photoNameEl) { photoNameEl.textContent = ""; photoNameEl.hidden = true; }
          if (photoClearBtn) { photoClearBtn.hidden = true; }
        })
        .catch(function () {
          appendItems([{ kind: "error", text: tr("err-network", "Could not reach the assistant.") }]);
        })
        .finally(function () {
          sending = false;
          if (sendBtn) {
            if (sendLabel) { sendBtn.textContent = sendLabel; }
            if (root.getAttribute("data-acting") !== "1") { sendBtn.disabled = false; }
          }
          inputEl.focus();
        });
    });
  }

  // Delegate clicks on card buttons and listen buttons
  var activeAudio = null;
  if (logEl) {
    logEl.addEventListener("click", function (event) {
      var target = event.target;
      if (!target || !target.closest) { return; }

      var answerBtn = target.closest("[data-card-answer]");
      if (answerBtn && !answerBtn.disabled) {
        var cardId = answerBtn.getAttribute("data-card-id");
        var answer = answerBtn.getAttribute("data-card-answer");
        var container = answerBtn.closest(".helper-card-actions");
        if (container) {
          Array.prototype.forEach.call(container.querySelectorAll("button"), function (b) {
            b.disabled = true;
          });
        }
        var fd = new FormData();
        fd.set("id", cardId);
        fd.set("answer", answer);
        postForm(confirmUrl, fd)
          .then(function (res) { return res.json(); })
          .then(function (data) {
            if (data.left !== undefined) { setVoiceLeft(data.left); }
            appendItems(data.items || []);
          })
          .catch(function () {
            appendItems([{ kind: "error", text: tr("err-network", "Could not reach the assistant.") }]);
          });
        return;
      }

      var speakBtn = target.closest("[data-speak]");
      if (speakBtn && !speakBtn.disabled) {
        var number = speakBtn.getAttribute("data-speak");
        var origLabel = speakBtn.textContent;
        speakBtn.disabled = true;
        speakBtn.textContent = tr("speaking-reply", "Playing...");
        if (activeAudio) {
          activeAudio.pause();
          activeAudio = null;
        }
        var sfd = new FormData();
        sfd.set("number", number);
        postForm(speakUrl, sfd)
          .then(function (res) {
            var ctype = res.headers.get("Content-Type") || "";
            if (!res.ok || ctype.indexOf("audio/") !== 0) {
              return res.json().then(function (data) {
                if (data.left !== undefined) { setVoiceLeft(data.left); }
                appendItems(data.items || []);
              });
            }
            return res.blob().then(function (blob) {
              var url = URL.createObjectURL(blob);
              var audio = new Audio(url);
              activeAudio = audio;
              audio.addEventListener("ended", function () {
                URL.revokeObjectURL(url);
                activeAudio = null;
              });
              return audio.play();
            });
          })
          .catch(function () {
            appendItems([{ kind: "error", text: tr("err-network", "Could not reach the assistant.") }]);
          })
          .finally(function () {
            speakBtn.disabled = false;
            speakBtn.textContent = origLabel;
          });
      }
    });
  }

  // Clear chat button
  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      clearBtn.disabled = true;
      var fd = new FormData();
      postForm(clearUrl, fd)
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (data.left !== undefined) { setVoiceLeft(data.left); }
          if (logEl) {
            while (logEl.firstChild) { logEl.removeChild(logEl.firstChild); }
            var empty = el("p", "quiet helper-empty", tr("empty", "Start by typing a message."));
            empty.id = "helper-empty";
            logEl.appendChild(empty);
          }
        })
        .catch(function () {
          appendItems([{ kind: "error", text: tr("err-network", "Could not reach the assistant.") }]);
        })
        .finally(function () {
          clearBtn.disabled = false;
        });
    });
  }

  window.HelperUI = {
    appendItems: appendItems,
    setVoiceLeft: setVoiceLeft,
    csrf: csrf,
  };
})();
