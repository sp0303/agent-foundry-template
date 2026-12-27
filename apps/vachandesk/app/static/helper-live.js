/* Live two-way voice session over Gemini's constrained WebSocket endpoint.
   Everything the model says is written with textContent only. */
(function () {
  "use strict";

  var root = document.getElementById("helper-app");
  var talkBtn = document.getElementById("helper-talk");
  var panel = document.getElementById("helper-live-panel");
  var stateEl = document.getElementById("helper-live-state");
  var timerEl = document.getElementById("helper-live-timer");
  var stopBtn = document.getElementById("helper-live-stop");
  var transcriptEl = document.getElementById("helper-live-transcript");
  if (!root || !talkBtn || !panel) { return; }

  var csrf = root.getAttribute("data-csrf") || "";
  var startUrl = root.getAttribute("data-live-start-url");
  var actUrl = root.getAttribute("data-live-act-url");
  var endUrl = root.getAttribute("data-live-end-url");
  var micUrl = root.getAttribute("data-mic-url");

  function tr(key, fallback) {
    return root.getAttribute("data-t-live-" + key) || fallback || "";
  }

  function setState(text) {
    if (stateEl) { stateEl.textContent = text; }
  }

  function setTimer(seconds) {
    if (!timerEl) { return; }
    var s = Math.max(0, Math.ceil(Number(seconds) || 0));
    timerEl.textContent = tr("seconds-left", "{seconds} s left").replace("{seconds}", String(s));
  }

  var RENEW_AT_MS = 6000;
  var FORCE_OPEN_AT_MS = 1500;
  var MAX_BUFFER_MS = 5000;
  var CLOSE_WAIT_MS = 1000;
  var CONNECTING_DELAY_MS = 2000;
  var MAX_RECOVERY_ATTEMPTS = 2;
  var TICK_MS = 200;

  var stream = null;
  var captureCtx = null;
  var workletNode = null;
  var playCtx = null;
  var nextPlayTime = 0;
  var playingSources = [];
  var timerHandle = null;
  var active = false;
  var current = null;
  var next = null;
  var lastLeft = 0;
  var resumeHandle = "";
  var renewing = false;
  var renewFailed = false;
  var pendingLost = false;
  var switching = false;
  var waitingForClose = false;
  var switchTimer = null;
  var closeWaitTimer = null;
  var recoveryAttempts = 0;
  var pendingToolResponses = [];
  var startController = null;
  var renewController = null;
  var audioBuffer = [];
  var currentYouLine = null;
  var currentItLine = null;

  function normalizeModel(raw) {
    var model = String(raw || "");
    if (model.indexOf("models/") !== 0) { model = "models/" + model; }
    return model;
  }

  function makeConn(info) {
    var seconds = Math.max(0, Number(info.seconds || 0));
    return {
      grantId: info.grant_id || "",
      token: info.token || "",
      address: info.address || "",
      model: normalizeModel(info.model),
      seconds: seconds,
      endTimeMs: Date.now() + seconds * 1000,
      ws: null,
      setupDone: false,
      closed: false,
      closingForSwitch: false,
      awaitingCloseCb: null,
      reported: false,
      goAway: false,
      turnOpen: false,
      inFlightTools: 0,
      usage: {
        promptText: 0,
        promptAudio: 0,
        responseText: 0,
        responseAudio: 0,
      },
    };
  }

  function parseDurationMs(value) {
    if (typeof value === "number" && isFinite(value)) {
      return Math.max(0, value * 1000);
    }
    if (typeof value !== "string") { return null; }
    var m = value.trim().match(/^([0-9]+(?:\.[0-9]+)?)\s*(s|ms)?$/i);
    if (!m) { return null; }
    var num = parseFloat(m[1]);
    if (!isFinite(num)) { return null; }
    return Math.max(0, m[2] && m[2].toLowerCase() === "ms" ? num : num * 1000);
  }

  function dailySecondsLeft() {
    var now = Date.now();
    var rem = 0;
    if (current) {
      rem += Math.max(0, (current.endTimeMs - now) / 1000);
    }
    if (next) {
      rem += Math.max(0, next.seconds);
    }
    rem += Math.max(0, lastLeft);
    return rem;
  }

  function isIdle(conn) {
    if (!conn) { return true; }
    return !conn.turnOpen && playingSources.length === 0 && conn.inFlightTools === 0;
  }

  function bytesToBase64(buffer) {
    var bytes = new Uint8Array(buffer);
    var binary = "";
    var chunk = 0x8000;
    for (var i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(binary);
  }

  function base64ToInt16(b64) {
    var binary = atob(b64);
    var len = binary.length;
    var bytes = new Uint8Array(len);
    for (var i = 0; i < len; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    return new Int16Array(bytes.buffer);
  }

  function stopPlayback() {
    while (playingSources.length) {
      var src = playingSources.pop();
      try { src.stop(); } catch (_err) {}
    }
    if (playCtx) {
      nextPlayTime = playCtx.currentTime;
    }
  }

  function stopCapture() {
    if (workletNode) {
      try { workletNode.disconnect(); } catch (_err) {}
      workletNode = null;
    }
    if (captureCtx) {
      try { captureCtx.close(); } catch (_err) {}
      captureCtx = null;
    }
    if (stream) {
      stream.getTracks().forEach(function (track) { track.stop(); });
      stream = null;
    }
    audioBuffer = [];
  }

  function playPcm24k(b64) {
    if (!playCtx) {
      var AudioCtx = window.AudioContext || window.webkitAudioContext;
      playCtx = new AudioCtx({ sampleRate: 24000 });
    }
    if (playCtx.state === "suspended") {
      playCtx.resume();
    }
    var pcm = base64ToInt16(b64);
    if (!pcm.length) { return; }
    var audioBufferNode = playCtx.createBuffer(1, pcm.length, 24000);
    var channel = audioBufferNode.getChannelData(0);
    for (var i = 0; i < pcm.length; i += 1) {
      channel[i] = pcm[i] / 0x8000;
    }
    var source = playCtx.createBufferSource();
    source.buffer = audioBufferNode;
    source.connect(playCtx.destination);
    var now = playCtx.currentTime;
    if (nextPlayTime < now) { nextPlayTime = now; }
    source.start(nextPlayTime);
    nextPlayTime += audioBufferNode.duration;
    playingSources.push(source);
    setState(tr("speaking", "Speaking"));
    source.addEventListener("ended", function () {
      var idx = playingSources.indexOf(source);
      if (idx !== -1) { playingSources.splice(idx, 1); }
      if (pendingLost && playingSources.length === 0) {
        cleanup(tr("lost", "Connection lost."), false);
        return;
      }
      if (active && playingSources.length === 0) {
        if (!switching) {
          setState(tr("listening", "Listening"));
        }
        maybeOpenNext();
      }
    });
  }

  function appendTranscript(kind, text) {
    if (!transcriptEl || !text) { return; }
    if (kind === "you") {
      currentItLine = null;
      if (!currentYouLine) {
        currentYouLine = document.createElement("p");
        currentYouLine.className = "helper-live-line";
        currentYouLine.textContent = tr("you-said", "You") + ": ";
        transcriptEl.appendChild(currentYouLine);
      }
      currentYouLine.textContent += text;
    } else {
      currentYouLine = null;
      if (!currentItLine) {
        currentItLine = document.createElement("p");
        currentItLine.className = "helper-live-line";
        currentItLine.textContent = tr("it-said", "Assistant") + ": ";
        transcriptEl.appendChild(currentItLine);
      }
      currentItLine.textContent += text;
    }
  }

  function appendEndFields(fd, conn) {
    fd.set("csrf", csrf);
    fd.set("grant_id", conn.grantId);
    fd.set("prompt_text_tokens", String(conn.usage.promptText));
    fd.set("prompt_audio_tokens", String(conn.usage.promptAudio));
    fd.set("response_text_tokens", String(conn.usage.responseText));
    fd.set("response_audio_tokens", String(conn.usage.responseAudio));
  }

  function addUsageMetadata(conn, meta) {
    if (!conn || !meta || typeof meta !== "object") { return; }
    var pDetails = meta.promptTokensDetails;
    if (Array.isArray(pDetails) && pDetails.length > 0) {
      pDetails.forEach(function (item) {
        var count = Math.max(0, Math.floor(Number(item && item.tokenCount) || 0));
        var mod = String((item && item.modality) || "").toUpperCase();
        if (mod === "AUDIO") {
          conn.usage.promptAudio += count;
        } else {
          conn.usage.promptText += count;
        }
      });
    } else {
      conn.usage.promptText += Math.max(0, Math.floor(Number(meta.promptTokenCount) || 0));
    }

    var rDetails = meta.responseTokensDetails;
    if (Array.isArray(rDetails) && rDetails.length > 0) {
      rDetails.forEach(function (item) {
        var count = Math.max(0, Math.floor(Number(item && item.tokenCount) || 0));
        var mod = String((item && item.modality) || "").toUpperCase();
        if (mod === "AUDIO") {
          conn.usage.responseAudio += count;
        } else {
          conn.usage.responseText += count;
        }
      });
    } else {
      conn.usage.responseAudio += Math.max(0, Math.floor(Number(meta.responseTokenCount) || 0));
    }
  }

  function reportConnEnd(conn, useBeacon) {
    if (!conn || !conn.grantId || conn.reported || !endUrl) { return; }
    conn.reported = true;
    var fd = new FormData();
    appendEndFields(fd, conn);
    if (useBeacon) {
      if (navigator.sendBeacon) {
        navigator.sendBeacon(endUrl, fd);
      } else {
        fetch(endUrl, { method: "POST", body: fd, credentials: "same-origin", keepalive: true });
      }
      return;
    }
    fetch(endUrl, { method: "POST", body: fd, credentials: "same-origin" })
      .then(function (res) { return res.json(); })
      .then(function (data) {
        if (data && data.left !== undefined) {
          lastLeft = Math.max(0, Number(data.left) || 0);
          if (window.HelperUI) {
            window.HelperUI.setVoiceLeft(data.left);
          }
        }
      })
      .catch(function () {});
  }

  function closeConn(conn, useBeacon) {
    if (!conn) { return; }
    conn.closed = true;
    if (conn.ws) {
      try { conn.ws.close(); } catch (_err) {}
      conn.ws = null;
    }
    reportConnEnd(conn, useBeacon);
  }

  function beginSwitch() {
    if (switching) { return; }
    switching = true;
    if (switchTimer) {
      window.clearTimeout(switchTimer);
    }
    switchTimer = window.setTimeout(function () {
      switchTimer = null;
      if (active && switching && !pendingLost) {
        setState(tr("connecting", "Connecting..."));
      }
    }, CONNECTING_DELAY_MS);
  }

  function endSwitch() {
    switching = false;
    waitingForClose = false;
    if (switchTimer) {
      window.clearTimeout(switchTimer);
      switchTimer = null;
    }
    if (closeWaitTimer) {
      window.clearTimeout(closeWaitTimer);
      closeWaitTimer = null;
    }
  }

  function closeAndWait(conn, callback) {
    var done = false;
    function finish() {
      if (done) { return; }
      done = true;
      waitingForClose = false;
      if (closeWaitTimer) {
        window.clearTimeout(closeWaitTimer);
        closeWaitTimer = null;
      }
      if (conn) {
        conn.awaitingCloseCb = null;
      }
      if (callback) { callback(); }
    }

    if (!conn || !conn.ws || conn.ws.readyState === WebSocket.CLOSED) {
      if (conn) {
        conn.closed = true;
        conn.ws = null;
        reportConnEnd(conn, false);
      }
      finish();
      return;
    }

    conn.closed = true;
    conn.closingForSwitch = true;
    waitingForClose = true;
    var sock = conn.ws;
    conn.ws = null;
    conn.awaitingCloseCb = finish;
    sock.addEventListener("close", finish);
    if (closeWaitTimer) {
      window.clearTimeout(closeWaitTimer);
    }
    closeWaitTimer = window.setTimeout(finish, CLOSE_WAIT_MS);
    try {
      sock.close();
    } catch (_err) {
      finish();
    }
    reportConnEnd(conn, false);
  }

  function abortInFlight() {
    if (startController) {
      try { startController.abort(); } catch (_err) {}
      startController = null;
    }
    if (renewController) {
      try { renewController.abort(); } catch (_err) {}
      renewController = null;
    }
    renewing = false;
  }

  function cleanup(statusText, useBeacon) {
    active = false;
    renewFailed = false;
    pendingLost = false;
    recoveryAttempts = 0;
    pendingToolResponses = [];
    endSwitch();
    abortInFlight();
    if (timerHandle) {
      window.clearInterval(timerHandle);
      timerHandle = null;
    }
    stopPlayback();
    stopCapture();
    resumeHandle = "";
    var oldCurrent = current;
    var oldNext = next;
    current = null;
    next = null;
    closeConn(oldCurrent, useBeacon);
    closeConn(oldNext, useBeacon);
    if (statusText) { setState(statusText); }
    talkBtn.disabled = Number(root.getAttribute("data-voice-left") || "0") <= 0
      || root.getAttribute("data-acting") === "1";
  }

  function drainAndLose() {
    if (!active) { return; }
    pendingLost = true;
    pendingToolResponses = [];
    endSwitch();
    abortInFlight();
    stopCapture();
    var oldCurrent = current;
    var oldNext = next;
    current = null;
    next = null;
    closeConn(oldCurrent, false);
    closeConn(oldNext, false);
    if (playingSources.length === 0) {
      cleanup(tr("lost", "Connection lost."), false);
    }
  }

  function markRenewFailed() {
    if (!active) { return; }
    renewFailed = true;
    var currOpen = current && !current.closed && current.ws && current.ws.readyState === WebSocket.OPEN;
    if (!currOpen) {
      drainAndLose();
    }
  }

  function sendAudioChunk(conn, data) {
    if (!conn || !conn.ws || conn.ws.readyState !== WebSocket.OPEN) { return; }
    conn.ws.send(JSON.stringify({
      realtimeInput: {
        audio: {
          data: bytesToBase64(data),
          mimeType: "audio/pcm;rate=16000",
        },
      },
    }));
  }

  function bufferAudio(chunk) {
    var now = Date.now();
    audioBuffer.push({ at: now, data: chunk });
    while (audioBuffer.length && (now - audioBuffer[0].at > MAX_BUFFER_MS)) {
      audioBuffer.shift();
    }
  }

  function flushAudioBuffer(conn) {
    if (!conn || !conn.ws || conn.ws.readyState !== WebSocket.OPEN) { return; }
    var now = Date.now();
    while (audioBuffer.length) {
      var item = audioBuffer.shift();
      if (now - item.at <= MAX_BUFFER_MS) {
        sendAudioChunk(conn, item.data);
      }
    }
  }

  function flushPendingToolResponses(conn) {
    if (!conn || !conn.ws || conn.ws.readyState !== WebSocket.OPEN) { return; }
    while (pendingToolResponses.length) {
      var payload = pendingToolResponses.shift();
      conn.ws.send(payload);
    }
  }

  function canRecover() {
    return Boolean(resumeHandle)
      && dailySecondsLeft() > 0
      && recoveryAttempts < MAX_RECOVERY_ATTEMPTS
      && !renewFailed
      && !pendingLost;
  }

  function handleSocketDrop(conn) {
    if (!active || conn.closed) { return; }
    if (conn === next) {
      next = null;
      if (canRecover()) {
        recoveryAttempts += 1;
        beginSwitch();
        closeAndWait(conn, function () {
          if (!active) { return; }
          startRenewal();
        });
        return;
      }
      closeConn(conn, false);
      markRenewFailed();
      return;
    }
    if (conn === current) {
      current = null;
      if (next && !next.closed) {
        beginSwitch();
        closeAndWait(conn, function () {
          if (!active || !next || next.closed || next.ws) { return; }
          openConnSocket(next);
        });
      } else if (renewing) {
        beginSwitch();
        closeAndWait(conn, function () {
          if (!active) { return; }
          if (next && !next.closed && !next.ws) {
            openConnSocket(next);
          }
        });
      } else if (pendingLost) {
        closeConn(conn, false);
        if (playingSources.length === 0) {
          cleanup(tr("lost", "Connection lost."), false);
        }
      } else if (canRecover()) {
        recoveryAttempts += 1;
        beginSwitch();
        closeAndWait(conn, function () {
          if (!active) { return; }
          startRenewal();
        });
      } else {
        closeConn(conn, false);
        drainAndLose();
      }
    }
  }

  function openConnSocket(conn) {
    if (!active || !conn || conn.closed || conn.ws) { return; }
    var wsUrl = conn.address + "?access_token=" + encodeURIComponent(conn.token);
    var sock = new WebSocket(wsUrl);
    conn.ws = sock;
    sock.addEventListener("open", function () {
      if (!active || conn.closed || sock !== conn.ws) { return; }
      sock.send(JSON.stringify({ setup: { model: conn.model } }));
    });
    sock.addEventListener("message", function (event) {
      if (!active || conn.closed) { return; }
      if (typeof event.data === "string") {
        handleMessage(conn, event.data);
      } else if (event.data && typeof event.data.text === "function") {
        event.data.text().then(function (text) {
          if (active && !conn.closed) { handleMessage(conn, text); }
        });
      }
    });
    sock.addEventListener("close", function () {
      handleSocketDrop(conn);
    });
    sock.addEventListener("error", function () {
      handleSocketDrop(conn);
    });
  }

  function switchToNext() {
    if (!active || !next || next.ws || next.closed) { return; }
    beginSwitch();
    if (waitingForClose) { return; }
    if (current && !current.closed) {
      var old = current;
      current = null;
      closeAndWait(old, function () {
        if (!active || !next || next.closed || next.ws) { return; }
        openConnSocket(next);
      });
    } else {
      current = null;
      openConnSocket(next);
    }
  }

  function maybeOpenNext() {
    if (!active || !next || next.ws || next.closed) { return; }
    if (!current || current.closed) {
      switchToNext();
      return;
    }
    var msLeft = current.endTimeMs - Date.now();
    if (isIdle(current) || msLeft <= FORCE_OPEN_AT_MS) {
      switchToNext();
    }
  }

  function startRenewal() {
    if (!active || next || renewing || renewFailed || lastLeft <= 0) { return; }
    renewing = true;
    var controller = (typeof AbortController === "function") ? new AbortController() : null;
    renewController = controller;
    var fd = new FormData();
    fd.set("csrf", csrf);
    if (resumeHandle) {
      fd.set("handle", resumeHandle);
    }
    fetch(startUrl, {
      method: "POST",
      body: fd,
      credentials: "same-origin",
      signal: controller ? controller.signal : undefined,
    })
      .then(function (res) {
        return res.json().then(function (data) {
          return { ok: res.ok, data: data };
        });
      })
      .then(function (result) {
        if (renewController === controller) { renewController = null; }
        renewing = false;
        var data = result && result.data;
        if (!active) {
          if (data && data.grant_id) {
            reportConnEnd(makeConn(data), false);
          }
          return;
        }
        if (!result.ok || !data || !data.token) {
          if (data && data.grant_id) {
            reportConnEnd(makeConn(data), false);
          }
          if (window.HelperUI && data && data.items) {
            window.HelperUI.appendItems(data.items);
          }
          markRenewFailed();
          return;
        }
        if (data.left !== undefined) {
          lastLeft = Math.max(0, Number(data.left) || 0);
        }
        next = makeConn(data);
        maybeOpenNext();
      })
      .catch(function (err) {
        if (renewController === controller) { renewController = null; }
        renewing = false;
        if (!active || (err && err.name === "AbortError")) { return; }
        markRenewFailed();
      });
  }

  function maybeRenew() {
    if (!active || !current || next || renewing || renewFailed) { return; }
    if (lastLeft <= 0) { return; }
    var msLeft = current.endTimeMs - Date.now();
    if (!current.goAway && msLeft > RENEW_AT_MS) { return; }
    startRenewal();
  }

  function tick() {
    if (!active) { return; }
    if (pendingLost && playingSources.length === 0) {
      cleanup(tr("lost", "Connection lost."), false);
      return;
    }
    var totalLeft = dailySecondsLeft();
    setTimer(totalLeft);

    if (current && !current.closed) {
      maybeRenew();
      maybeOpenNext();
      var currLeftMs = current.endTimeMs - Date.now();
      if (currLeftMs <= 0) {
        if (next && !next.closed) {
          switchToNext();
        } else if (renewing) {
          beginSwitch();
          var expiring = current;
          current = null;
          closeAndWait(expiring, function () {
            if (!active) { return; }
            if (next && !next.closed && !next.ws) {
              openConnSocket(next);
            }
          });
        } else if (renewFailed) {
          drainAndLose();
        } else if (lastLeft <= 0) {
          setTimer(0);
          cleanup(tr("time-up", "Voice time is used up."), false);
        } else {
          beginSwitch();
          var expiring2 = current;
          current = null;
          startRenewal();
          closeAndWait(expiring2, function () {
            if (!active) { return; }
            if (next && !next.closed && !next.ws) {
              openConnSocket(next);
            }
          });
        }
      }
    } else if (next && !next.closed && !next.ws && !waitingForClose) {
      switchToNext();
    } else if (!next && !renewing && !pendingLost && totalLeft <= 0) {
      setTimer(0);
      cleanup(tr("time-up", "Voice time is used up."), false);
    }
  }

  function handleToolCall(conn, msg) {
    var calls = (msg.toolCall && msg.toolCall.functionCalls) || [];
    if (!calls.length) { return; }
    conn.inFlightTools += 1;
    var promises = calls.map(function (call) {
      var fd = new FormData();
      fd.set("csrf", csrf);
      fd.set("name", call.name || "");
      fd.set("args", JSON.stringify(call.args || {}));
      return fetch(actUrl, { method: "POST", body: fd, credentials: "same-origin" })
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (data.left !== undefined) {
            lastLeft = Math.max(0, Number(data.left) || 0);
          }
          if (window.HelperUI) {
            if (data.left !== undefined) { window.HelperUI.setVoiceLeft(data.left); }
            if (data.items && data.items.length) { window.HelperUI.appendItems(data.items); }
          }
          return {
            id: call.id,
            name: call.name,
            response: data.response || { error: "failed" },
          };
        })
        .catch(function () {
          return {
            id: call.id,
            name: call.name,
            response: { error: "network error" },
          };
        });
    });

    Promise.all(promises).then(function (responses) {
      conn.inFlightTools = Math.max(0, conn.inFlightTools - 1);
      if (!active) { return; }
      var payload = JSON.stringify({
        toolResponse: { functionResponses: responses },
      });
      if (!conn.closed && conn.setupDone && conn.ws && conn.ws.readyState === WebSocket.OPEN) {
        conn.ws.send(payload);
      } else if (current && !current.closed && current.setupDone && current.ws && current.ws.readyState === WebSocket.OPEN) {
        current.ws.send(payload);
      } else if (switching || (next && !next.closed)) {
        pendingToolResponses.push(payload);
      }
      maybeOpenNext();
    });
  }

  function handleMessage(conn, raw) {
    var msg;
    try { msg = JSON.parse(raw); } catch (_err) { return; }

    if (msg.sessionResumptionUpdate) {
      var sru = msg.sessionResumptionUpdate;
      if (sru.resumable !== false && sru.newHandle) {
        resumeHandle = String(sru.newHandle);
      }
    }

    if (msg.goAway) {
      if (conn === current) {
        var leftMs = parseDurationMs(msg.goAway.timeLeft);
        if (leftMs !== null) {
          var goAwayEnd = Date.now() + leftMs;
          if (goAwayEnd < conn.endTimeMs) {
            conn.endTimeMs = goAwayEnd;
          }
        }
        conn.goAway = true;
        maybeRenew();
      }
    }

    if (msg.setupComplete !== undefined) {
      conn.setupDone = true;
      recoveryAttempts = 0;
      if (conn === next) {
        current = next;
        next = null;
      }
      if (conn === current) {
        endSwitch();
        flushAudioBuffer(current);
        flushPendingToolResponses(current);
        setState(playingSources.length > 0 ? tr("speaking", "Speaking") : tr("listening", "Listening"));
      }
      return;
    }

    if (msg.toolCall) {
      handleToolCall(conn, msg);
      return;
    }

    var content = msg.serverContent;
    if (!content) { return; }

    if (content.turnComplete && msg.usageMetadata) {
      addUsageMetadata(conn, msg.usageMetadata);
    }

    if (content.interrupted) {
      conn.turnOpen = false;
      stopPlayback();
      if (active) {
        setState(tr("listening", "Listening"));
        if (conn === current) { maybeOpenNext(); }
      }
      return;
    }

    if (content.inputTranscription && content.inputTranscription.text) {
      appendTranscript("you", content.inputTranscription.text);
    }
    if (content.outputTranscription && content.outputTranscription.text) {
      appendTranscript("it", content.outputTranscription.text);
    }

    var parts = (content.modelTurn && content.modelTurn.parts) || [];
    if (parts.length) {
      conn.turnOpen = true;
    }
    parts.forEach(function (part) {
      if (part.inlineData && part.inlineData.data) {
        playPcm24k(part.inlineData.data);
      }
    });

    if (content.turnComplete) {
      conn.turnOpen = false;
      if (conn === current) { maybeOpenNext(); }
    }
  }

  function startSession() {
    if (active) { return; }
    active = true;
    renewing = false;
    renewFailed = false;
    pendingLost = false;
    recoveryAttempts = 0;
    pendingToolResponses = [];
    endSwitch();
    resumeHandle = "";
    audioBuffer = [];
    lastLeft = 0;
    talkBtn.disabled = true;
    panel.hidden = false;
    if (transcriptEl) {
      while (transcriptEl.firstChild) { transcriptEl.removeChild(transcriptEl.firstChild); }
    }
    currentYouLine = null;
    currentItLine = null;
    setState(tr("asking-mic", "Asking for the microphone..."));

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      cleanup(tr("mic-refused", "Microphone access was refused."), false);
      return;
    }

    navigator.mediaDevices.getUserMedia({ audio: true })
      .then(function (mediaStream) {
        if (!active) {
          mediaStream.getTracks().forEach(function (t) { t.stop(); });
          return null;
        }
        stream = mediaStream;
        setState(tr("connecting", "Connecting..."));
        var controller = (typeof AbortController === "function") ? new AbortController() : null;
        startController = controller;
        var fd = new FormData();
        fd.set("csrf", csrf);
        return fetch(startUrl, {
          method: "POST",
          body: fd,
          credentials: "same-origin",
          signal: controller ? controller.signal : undefined,
        });
      })
      .then(function (res) {
        if (!res) { return null; }
        return res.json().then(function (data) {
          return { ok: res.ok, data: data };
        });
      })
      .then(function (result) {
        startController = null;
        if (!result) { return null; }
        var data = result.data;
        if (!active) {
          if (data && data.grant_id) {
            reportConnEnd(makeConn(data), false);
          }
          return null;
        }
        if (!result.ok || !data || !data.token) {
          if (data && data.grant_id) {
            reportConnEnd(makeConn(data), false);
          }
          if (window.HelperUI && data) {
            if (data.left !== undefined) { window.HelperUI.setVoiceLeft(data.left); }
            if (data.items) { window.HelperUI.appendItems(data.items); }
          }
          cleanup(tr("lost", "Connection lost."), false);
          return null;
        }

        lastLeft = data.left !== undefined ? Math.max(0, Number(data.left) || 0) : 0;
        current = makeConn(data);
        setTimer(dailySecondsLeft());
        timerHandle = window.setInterval(tick, TICK_MS);

        var AudioCtx = window.AudioContext || window.webkitAudioContext;
        captureCtx = new AudioCtx();
        return captureCtx.audioWorklet.addModule(micUrl).then(function () {
          if (!active) { return; }
          var source = captureCtx.createMediaStreamSource(stream);
          workletNode = new AudioWorkletNode(captureCtx, "helper-mic");
          workletNode.port.onmessage = function (ev) {
            if (!active || pendingLost) { return; }
            var chunk = ev.data;
            if (!chunk) { return; }
            if (switching || (next && next.ws) || !current || !current.setupDone || !current.ws || current.ws.readyState !== WebSocket.OPEN) {
              bufferAudio(chunk);
              return;
            }
            sendAudioChunk(current, chunk);
          };
          source.connect(workletNode);
          workletNode.connect(captureCtx.destination);
          openConnSocket(current);
        });
      })
      .catch(function (err) {
        startController = null;
        if (err && err.name === "AbortError") { return; }
        if (err && (err.name === "NotAllowedError" || err.name === "PermissionDeniedError")) {
          cleanup(tr("mic-refused", "Microphone access was refused."), false);
        } else {
          cleanup(tr("lost", "Connection lost."), false);
        }
      });
  }

  talkBtn.addEventListener("click", startSession);
  if (stopBtn) {
    stopBtn.addEventListener("click", function () {
      cleanup(tr("stopped", "Stopped."), false);
    });
  }
  window.addEventListener("pagehide", function () {
    if (active || current || next || renewing) {
      cleanup("", true);
    }
  });
})();
