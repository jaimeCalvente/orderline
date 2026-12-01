// A test call from the browser: microphone to the same pipeline a phone call uses, the agent's voice back,
// and the conversation and cart as they happen.
import { $, api, h, money } from "./dom.js";
import { icon } from "./icons.js";
import { shell } from "./shell.js";

const OUT_RATE = 24000;
let socket = null;
let context = null;
let micStream = null;
let playHead = 0;
let playing = [];

function setStatus(...children) {
  $("#status").replaceChildren(...children);
}

function intro(voice) {
  if (!voice.available) {
    setStatus(
      h("h2", { class: "aside-h" }, "The voice pipeline isn't ready"),
      h("p", {}, voice.reason),
      h("p", {}, h("small", {}, "Test calls run through voice detection, faster-whisper, the model in Ollama and Kokoro, all on this machine.")));
    return;
  }
  const engine = voice.engine === "realtime" ? "OpenAI Realtime (paid per minute)" : `this machine: faster-whisper ${voice.whisper}, ${voice.model} in Ollama, Kokoro`;
  setStatus(
    h("p", {}, `The agent runs on ${engine}. Speak English or Spanish, order from the menu, change your mind, interrupt it.`),
    h("p", {}, h("small", {}, "The call is recorded on this machine, like a phone call, and appears on the board and in call review.")),
    h("div", {}, h("button", { class: "btn primary", type: "button", id: "start", onclick: start }, icon("phone"), "Start the call")));
}

function playPcm(buffer) {
  const samples = new Int16Array(buffer);
  if (!samples.length) return;
  const audio = context.createBuffer(1, samples.length, OUT_RATE);
  const channel = audio.getChannelData(0);
  for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 0x8000;
  const source = context.createBufferSource();
  source.buffer = audio;
  source.connect(context.destination);
  playHead = Math.max(playHead, context.currentTime + 0.02);
  source.start(playHead);
  playHead += audio.duration;
  playing.push(source);
  source.onended = () => { playing = playing.filter((s) => s !== source); };
}

function clearPlayback() {
  for (const source of playing) { try { source.stop(); } catch { /* already stopped */ } }
  playing = [];
  playHead = context ? context.currentTime : 0;
}

function line(role, text) {
  const list = $("#lines");
  if (!list) return;
  list.append(h("div", { class: `turn${role === "agent" ? " agent" : ""}` }, h("time"),
    role === "agent" ? h("span", { class: "av sm agent" }, icon("phone", "s")) : h("span", { class: "av sm cx" }, icon("user", "s")),
    h("div", { class: "say" }, text)));
  list.scrollTop = list.scrollHeight;
}

function showCart(cart) {
  $("#mini-cart").replaceChildren(...(cart.lines.length ? cart.lines.map((l) => h("div", { class: "t-line" },
    h("span", { class: "q num" }, l.quantity), h("b", {}, l.size_name && !["regular", "normal"].includes(l.size_name) ? `${l.name}, ${l.size_name}` : l.name),
    h("span", { class: "p num" }, money(l.total)), l.modifiers.length ? h("small", {}, l.modifiers.join(", ")) : null))
    : [h("div", { class: "t-line none" }, "Nothing in the cart yet.")]),
  h("div", { class: "t-line" }, h("span"), h("b", {}, "Subtotal"), h("span", { class: "p num" }, money(cart.subtotal))));
}

async function start() {
  $("#start").disabled = true;
  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch {
    setStatus(h("p", {}, "The browser didn't allow the microphone. Allow it for this page and try again."));
    return;
  }
  context = new AudioContext();
  await context.audioWorklet.addModule("/static/mic-worklet.js");
  const mic = context.createMediaStreamSource(micStream);
  const capture = new AudioWorkletNode(context, "mic-capture");
  mic.connect(capture);

  const meter = h("i");
  const reply = h("b", { class: "num" }, "–");
  setStatus(
    h("div", { class: "c-head" }, h("h1", {}, "On the call", h("span", { class: "tag-live" }, h("span", { class: "pulse" }), "Live")),
      h("div", { class: "acts" }, h("a", { class: "btn", id: "open", href: "/", hidden: true }, "Open on the board"),
        h("button", { class: "btn primary", type: "button", onclick: hangUp }, icon("stop", "s"), "Hang up"))),
    h("div", { class: "meter", "aria-hidden": "true" }, meter),
    h("p", { class: "keyrow" }, h("span", {}, "Last reply ", reply, " ms")),
    h("div", { class: "convo", id: "lines" }),
    h("div", { class: "t-lines", id: "mini-cart" }));
  showCart({ lines: [], subtotal: "0" });

  const scheme = location.protocol === "https:" ? "wss" : "ws";
  socket = new WebSocket(`${scheme}://${location.host}/ws/test-call`);
  socket.binaryType = "arraybuffer";
  capture.port.onmessage = ({ data }) => {
    meter.style.width = `${Math.min(100, data.level * 140)}%`;
    if (socket.readyState === WebSocket.OPEN) socket.send(data.pcm);
  };
  socket.onmessage = ({ data }) => {
    if (data instanceof ArrayBuffer) { playPcm(data); return; }
    const message = JSON.parse(data);
    if (message.type === "clear") clearPlayback();
    else if (message.type === "call") { const open = $("#open"); open.href = `/calls/${message.id}`; open.hidden = false; }
    else if (message.type === "caller" || message.type === "agent") line(message.type, message.text);
    else if (message.type === "cart") showCart(message.cart);
    else if (message.type === "reply") reply.textContent = message.total_ms;
  };
  socket.onclose = (event) => {
    stopAudio();
    if (event.reason) $("#status").append(h("p", {}, event.reason));
    $("#status").append(h("p", {}, "The call has ended. ", h("a", { href: "/calls" }, "See it in call review"), "."));
  };
}

function stopAudio() {
  if (micStream) micStream.getTracks().forEach((track) => track.stop());
  if (context) context.close();
  micStream = null;
  context = null;
}

function hangUp() {
  if (socket) socket.close();
}

await shell();
intro(await api("/api/voice"));
