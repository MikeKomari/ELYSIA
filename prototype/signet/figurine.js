// ELYSIA 3D figurine (ADR 0014): loads the owner's MMD model (.pmx, imported by tools/import_model.py into
// assets/model/, git-ignored) and brings it to life with procedural animation. No motion files needed:
//   - talking: mouth shapes (あ い う え お) driven by the voice level the core streams (--level)
//   - blinking, breathing, weight shift, a small bow when she appears
//   - head and eyes follow the mouse; state poses: listening leans in, thinking looks up, error droops
//   - hair and dress move with the model's own physics (Bullet via ammo.js), if it loads
// It reads ELYSIA's state from the page (body[data-state], --level, .hud) and never talks to the core.
// Turned off with the LITE button (or M): everything is disposed, the signet comes back.
import * as THREE from "three";
import { MMDLoader } from "three/addons/loaders/MMDLoader.js";
import { MMDAnimationHelper } from "three/addons/animation/MMDAnimationHelper.js";

const MODEL = window.ELYSIA_MODEL;
const BASE = "assets/model/";
const FPS = 30;                       // enough for a calm character; halves GPU/CPU vs 60
const body = document.body;
const host = document.getElementById("figure");

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const ease = (cur, target, rate, dt) => cur + (target - cur) * (1 - Math.exp(-rate * dt));
const smooth = (x) => x * x * (3 - 2 * x);
// Gestures she plays at random (seconds). CHEEK: right-arm pose that brings her index finger to her cheek.
const GESTURES = { wink: { dur: 1.1 }, cheek: { dur: 2.6 }, tilt: { dur: 1.8 }, nod: { dur: 1.0 }, sparkle: { dur: 1.4 } };
// Found by a numeric search against her bones (finger tip to cheek, joints in natural ranges).
const CHEEK = { arm: [-2, 1.29, -1.09], elbow: [-1.01, 2.39, -.69], wrist: [-.61, .38, .62], curl: 1.1 };
const noise = (t, seed) => Math.sin(t * 1.3 + seed) * .5 + Math.sin(t * .71 + seed * 2.1) * .3 + Math.sin(t * 2.3 + seed * .7) * .2;

let ammoPromise = null;
function loadAmmo() {             // physics engine, loaded once, only when the model is on
  if (window.Ammo && window.Ammo.btVector3) return Promise.resolve(true);
  ammoPromise ??= new Promise((resolve) => {
    const s = document.createElement("script");
    s.src = "vendor/three/addons/libs/ammo.wasm.js";
    s.onload = () => window.Ammo({ locateFile: (f) => `vendor/three/addons/libs/${f}` })
      .then((lib) => { window.Ammo = lib; resolve(true); }, () => resolve(false));
    s.onerror = () => resolve(false);
    document.head.appendChild(s);
  });
  return ammoPromise;
}

class Figure {
  constructor() { this.running = false; this.pointer = { x: 0, y: 0 }; this.onPointer = (e) => {
    this.pointer.x = clamp(e.clientX / innerWidth * 2 - 1, -1, 1);
    this.pointer.y = clamp(e.clientY / innerHeight * 2 - 1, -1, 1);
  }; }

  async start() {
    if (this.running || this.loading) return;
    this.loading = true;
    try {
      const physics = await loadAmmo();
      const renderer = this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "low-power" });
      renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
      renderer.setSize(innerWidth, innerHeight);
      renderer.setClearColor(0x000000, 0);
      host.appendChild(renderer.domElement);
      const scene = this.scene = new THREE.Scene();
      scene.add(new THREE.AmbientLight(0xb4a9c4, 1.55));            // muted, slightly lavender
      const key = new THREE.DirectionalLight(0xffeef4, 1.25); key.position.set(-1, 1.4, 1.5); scene.add(key);
      const rim = new THREE.DirectionalLight(0x8fa6d6, .7); rim.position.set(1.2, .8, -1); scene.add(rim);
      this.camera = new THREE.PerspectiveCamera(24, innerWidth / innerHeight, 1, 400);

      const mesh = this.mesh = await new MMDLoader().loadAsync(BASE + MODEL.file);
      scene.add(mesh);
      this.helper = new MMDAnimationHelper({ afterglow: 2 });
      this.helper.add(mesh, { physics, warmup: 90 });
      this.physics = physics;
      this.frame();
      this.rig();
      this.t0 = performance.now(); this.last = this.t0; this.acc = 0;
      addEventListener("pointermove", this.onPointer);
      this.onResize = () => { renderer.setSize(innerWidth, innerHeight); this.frame(); };
      addEventListener("resize", this.onResize);
      this.running = true;
      body.classList.add("figure-ready");
      this.loop = this.loop.bind(this);
      requestAnimationFrame(this.loop);
      console.info(`ELYSIA figurine: ${MODEL.name} (${physics ? "with" : "without"} physics). ${MODEL.credit || ""}`);
    } catch (err) {
      console.warn("ELYSIA figurine: could not load the model, keeping the signet.", err);
      this.stop();
      body.classList.add("figure-failed");
    } finally {
      this.loading = false;
    }
  }

  frame() {                         // half-body shot: waist to just above the head, measured from her bones
    const head = this.mesh.skeleton.getBoneByName("頭");
    const top = head ? head.getWorldPosition(new THREE.Vector3()).y + 4.2 : 22;
    const bottom = top * .56;
    const h = top - bottom, cy = bottom + h * .5;
    const fov = THREE.MathUtils.degToRad(this.camera.fov);
    this.camera.aspect = innerWidth / innerHeight;
    this.camera.position.set(0, cy + h * .04, (h * .5) / Math.tan(fov / 2));
    this.camera.lookAt(0, cy, 0);
    this.camera.updateProjectionMatrix();
  }

  rig() {                           // bones and morphs we drive; rest poses kept so every frame is absolute
    const sk = this.mesh.skeleton, dict = this.mesh.morphTargetDictionary;
    const bone = (n) => sk.getBoneByName(n) || null;
    this.b = {};
    for (const n of ["センター", "グルーブ", "上半身", "上半身2", "首", "頭", "両目", "左肩", "右肩", "左腕", "右腕", "左ひじ", "右ひじ", "左手首", "右手首",
                     "右人指１", "右人指２", "右人指３", "右中指１", "右中指２", "右中指３", "右薬指１", "右薬指２", "右薬指３", "右小指１", "右小指２", "右小指３", "右親指１", "右親指２"]) {
      const b = bone(n);
      if (b) this.b[n] = { bone: b, q: b.quaternion.clone(), p: b.position.clone() };
    }
    this.m = (n) => dict[n] ?? dict[n + " "] ?? null;
    this.morph = {};                // current eased weights
    this.vowel = "あ"; this.nextVowel = 0; this.blinkAt = 1.5; this.blinkT = -1;
    this.look = { x: 0, y: 0 }; this.lean = 0; this.tilt = 0; this.upLook = 0; this.mouth = 0;
    this.gesture = null; this.nextGesture = 4; this.talkUntil = 0; this.lastGesture = "";
    this._e = new THREE.Euler(); this._q = new THREE.Quaternion();
  }

  pose(name, x, y, z) {
    const r = this.b[name]; if (!r) return;
    this._q.setFromEuler(this._e.set(x, y, z, "YXZ"));
    r.bone.quaternion.copy(r.q).multiply(this._q);
  }

  poseMix(name, a, b, w) {          // blend two poses smoothly (quaternion slerp, not a straight Euler lerp)
    const r = this.b[name]; if (!r) return;
    this._q.setFromEuler(this._e.set(a[0], a[1], a[2], "YXZ"));
    if (w > 0) this._q.slerp((this._q2 ||= new THREE.Quaternion()).setFromEuler(this._e.set(b[0], b[1], b[2], "YXZ")), w);
    r.bone.quaternion.copy(r.q).multiply(this._q);
  }

  setMorph(name, target, rate, dt) {
    const i = this.m(name); if (i === null) return;
    const v = ease(this.morph[name] ?? 0, target, rate, dt);
    this.morph[name] = v;
    this.mesh.morphTargetInfluences[i] = clamp(v, 0, 1);
  }

  // ---- gestures: short, random flourishes layered on top of the idle motion ----
  play(name, t) {                    // t omitted: starts on the next frame
    if (GESTURES[name]) { this.gesture = { name, t0: t ?? null, dur: GESTURES[name].dur }; this.lastGesture = name; }
  }

  pickGesture(t, st) {
    if (this.gesture && t - this.gesture.t0 > this.gesture.dur) this.gesture = null;
    if (this.gesture || t < this.nextGesture) return;
    const pool = st === "speaking" ? ["wink", "cheek", "tilt", "nod", "sparkle", "wink", "tilt"]
               : st === "idle" ? ["wink", "tilt", "cheek"] : [];
    const options = pool.filter(n => n !== this.lastGesture);
    if (options.length) this.play(options[(Math.random() * options.length) | 0], t);
    this.nextGesture = t + (st === "speaking" ? 2.5 + Math.random() * 3 : 9 + Math.random() * 8);
  }

  // the mouth moves whenever she talks: from the voice level, or from her text when there is no audio
  heard(text, turn) {
    if (turn !== this.turn) { this.turn = turn; this.heardLen = 0; this.sawAudio = false; this.speakAt = this.now; }
    const added = Math.max(0, text.length - this.heardLen);
    this.heardLen = text.length;
    this.talkUntil = Math.max(this.talkUntil, this.now) + added * .055;
  }

  animate(t, dt) {
    this.now = t;
    const st = body.dataset.state || "idle";
    let level = parseFloat(body.style.getPropertyValue("--level")) || 0;
    if (performance.now() - (window.__elysiaLevelAt || -1e9) < 600) this.sawAudio = true;
    // No voice output (voice off, or the voice service failing for 2 s): move the mouth from her text instead.
    const textDriven = !this.sawAudio && (window.__elysiaSpeechOut === false || t - (this.speakAt ?? t) > 2);
    if (textDriven && t < this.talkUntil) level = .25 + Math.max(0, noise(t * 6, 9)) * .5;
    else if (st !== "speaking") level = 0;
    if (this.gesture && this.gesture.t0 === null) this.gesture.t0 = t;
    this.pickGesture(t, st);
    const gs = this.gesture, gp = gs ? clamp((t - gs.t0) / gs.dur, 0, 1) : 0;
    const env = gs ? smooth(clamp(gp / .22, 0, 1)) * smooth(clamp((1 - gp) / .22, 0, 1)) : 0;
    const G = (n) => (gs && gs.name === n && Number.isFinite(env) ? env : 0);
    const appear = clamp((t - .2) / 1.6, 0, 1), bow = Math.sin(appear * Math.PI) * .32;   // small bow on arrival

    // where to look: the mouse, upward while thinking, straight at the owner while listening
    const tx = st === "thinking" ? -.35 : st === "listening" ? 0 : this.pointer.x * .55;
    const ty = st === "thinking" ? -.45 : st === "listening" ? .05 : this.pointer.y * .35;
    this.look.x = ease(this.look.x, tx + noise(t * .4, 1) * .06, 3, dt);
    this.look.y = ease(this.look.y, ty + noise(t * .35, 2) * .04, 3, dt);
    this.lean = ease(this.lean, st === "listening" ? .07 : st === "error" ? .1 : 0, 4, dt);
    this.tilt = ease(this.tilt, st === "listening" ? .14 : st === "thinking" ? -.1 : st === "error" ? .08 : 0, 3, dt);

    const breath = Math.sin(t * 2 * Math.PI / 4.2);
    const sway = Math.sin(t * 2 * Math.PI / 7.5);
    const talk = level;
    const nod = talk * Math.sin(t * 9) * .05 + talk * .03;

    const c = this.b["センター"];
    if (c) c.bone.position.copy(c.p).add(new THREE.Vector3(sway * .18, breath * .04 - this.lean * .6, 0));
    this.pose("グルーブ", 0, sway * .05, sway * .015);
    this.pose("上半身", breath * .012 + this.lean + bow, -this.look.x * .12, -sway * .02);
    this.pose("上半身2", breath * .01, -this.look.x * .1, 0);
    const gNod = G("nod") * Math.sin(gp * Math.PI * 4) * .12;
    const gTilt = G("tilt") * .22 - G("cheek") * .14 + G("wink") * .1;    // cheek: lean into her hand
    this.pose("首", this.look.y * .25 + nod + gNod, -this.look.x * .3, this.tilt * .4 + gTilt * .4);
    this.pose("頭", this.look.y * .35 + nod * .6 + gNod * .6, -this.look.x * .4 - G("cheek") * .06, this.tilt * .6 + gTilt * .6 + noise(t * .3, 3) * .02);
    this.pose("両目", this.look.y * .12, -this.look.x * .18, 0);

    // arms rest by her sides and swing a little; a soft gesture while she talks
    const g = talk * .5 + (st === "speaking" ? Math.max(0, noise(t * .8, 5)) * .12 : 0);
    this.pose("左肩", 0, 0, -.04);
    this.pose("右肩", 0, 0, .04);
    this.pose("左腕", sway * .03, -.1, -.62 + breath * .015 + g * .15);
    const ch = G("cheek");             // right hand up to her cheek, index finger out
    this.poseMix("右腕", [-sway * .03, .1, .62 - breath * .015 - g * .25], CHEEK.arm, ch);
    this.pose("左ひじ", 0, -.25 - g * .3, 0);
    this.poseMix("右ひじ", [0, .25 + g * .6, 0], CHEEK.elbow, ch);
    this.pose("左手首", 0, 0, .08);
    this.poseMix("右手首", [0, 0, -.08 - g * .2], CHEEK.wrist, ch);
    for (const f of ["中", "薬", "小"]) for (const k of ["１", "２", "３"]) this.pose(`右${f}指${k}`, 0, 0, ch * CHEEK.curl);
    for (const k of ["１", "２"]) this.pose(`右親指${k}`, 0, ch * .5, 0);

    // mouth: vowel shapes follow the voice level
    if (talk > .06 && t > this.nextVowel) {
      const vowels = ["あ", "あ", "い", "う", "え", "お"];
      this.vowel = vowels[(Math.random() * vowels.length) | 0];
      this.nextVowel = t + .07 + Math.random() * .08;
    }
    this.mouth = ease(this.mouth, clamp(talk * 1.5, 0, .9), 18, dt);
    for (const v of ["あ", "い", "う", "え", "お"]) this.setMorph(v, v === this.vowel ? this.mouth : 0, 20, dt);

    // blinking: every 2-6 s, sometimes twice
    if (this.blinkT < 0 && t > this.blinkAt) this.blinkT = 0;
    let blink = 0;
    if (this.blinkT >= 0) {
      this.blinkT += dt;
      blink = Math.sin(clamp(this.blinkT / .16, 0, 1) * Math.PI);
      if (this.blinkT > .16) { this.blinkT = -1; this.blinkAt = t + (Math.random() < .2 ? .18 : 2 + Math.random() * 4); }
    }
    const i = this.m("まばたき"); if (i !== null) this.mesh.morphTargetInfluences[i] = (st === "error" ? .35 : blink) * (1 - G("wink")) * (1 - G("tilt"));
    this.setMorph("ウィンク", G("wink") + G("cheek") * (gs && gs.wink ? 1 : 0), 14, dt);
    this.setMorph("笑い", G("tilt") * .9, 10, dt);
    this.setMorph("脸红", G("cheek") * .8 + G("wink") * .3, 6, dt);
    this.setMorph("星目 ", G("sparkle"), 8, dt);
    this.setMorph("にやり", G("wink") * .35, 8, dt);

    // expression per state
    const smile = st === "speaking" ? .45 : st === "idle" ? .3 : st === "listening" ? .2 : 0;
    this.setMorph("口角上げ", smile, 3, dt);
    this.setMorph("喜び", st === "speaking" ? .3 : 0, 3, dt);
    this.setMorph("困る", st === "thinking" ? .35 : st === "error" ? .6 : 0, 3, dt);
    this.setMorph("悲しい", st === "error" ? .4 : 0, 3, dt);
    this.setMorph("照れ", st === "listening" ? .25 : 0, 2, dt);
  }

  // ---- end of animate ----

  loop(now) {
    if (!this.running) return;
    requestAnimationFrame(this.loop);
    const dt = Math.min(.1, (now - this.last) / 1000); this.last = now;
    this.acc += dt;
    if (this.acc < 1 / FPS || document.hidden || !body.classList.contains("hud")) return;
    const step = this.acc; this.acc = 0;
    this.animate((now - this.t0) / 1000, step);
    this.helper.update(step);          // physics for hair and dress (no-op without Ammo)
    this.renderer.render(this.scene, this.camera);
  }

  stop() {                              // free everything: GPU textures, buffers, the WebGL context
    this.running = false;
    removeEventListener("pointermove", this.onPointer);
    if (this.onResize) removeEventListener("resize", this.onResize);
    if (this.mesh) {
      try { this.helper?.remove(this.mesh); } catch { /* helper may not have it */ }
      this.mesh.geometry.dispose();
      for (const m of [].concat(this.mesh.material)) {
        for (const k of ["map", "matcap", "gradientMap", "envMap", "alphaMap"]) m[k]?.dispose?.();
        m.dispose();
      }
    }
    if (this.renderer) { this.renderer.dispose(); this.renderer.forceContextLoss(); this.renderer.domElement.remove(); }
    this.mesh = this.scene = this.helper = this.renderer = null;
    body.classList.remove("figure-ready");
  }
}

const figure = new Figure();
addEventListener("elysia:subtitle", (e) => { if (e.detail.who === "elysia" && figure.mesh) figure.heard(e.detail.text, e.detail.turn); });
if (new URLSearchParams(location.search).has("debug")) window.__figure = figure;
const wanted = () => localStorage.getItem("elysia.model") !== "off";

async function sync() {
  if (wanted() && !body.classList.contains("booting")) await figure.start();
  else if (!wanted() && (figure.running || figure.renderer)) figure.stop();
}

if (!MODEL) {
  body.classList.add("figure-none");
} else if (location.protocol === "file:") {
  // browsers refuse to load models and WebAssembly from file:// pages
  console.warn("ELYSIA figurine: open the page over http (python -m elysia --dev serves it) to see the 3D model.");
  body.classList.add("figure-none");
} else {
  body.classList.add("figure-available");
  addEventListener("elysia:model", sync);
  // start after the boot animation: the signet draws itself, then she appears
  let booting = body.classList.contains("booting");
  new MutationObserver(() => {
    const now = body.classList.contains("booting");
    if (booting && !now) sync();          // react only to the end of the boot animation
    booting = now;
  }).observe(body, { attributes: true, attributeFilter: ["class"] });
  sync();
}
