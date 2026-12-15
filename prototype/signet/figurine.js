// ELYSIA 3D figurine (ADR 0014): loads the owner's MMD model (.pmx, imported by tools/import_model.py into
// assets/model/, git-ignored) and brings it to life with procedural animation. No motion files needed:
//   - talking: mouth shapes (あ い う え お) driven by the voice level the core streams (--level)
//   - blinking, breathing, weight shift, a small bow when she appears
//   - head and eyes follow the mouse; state poses: listening leans in, thinking looks up, error droops
//   - hair and dress move with the model's own physics (Bullet via ammo.js), if it loads
//   - emotions: the core sends `emote` (from tags like <wink> in her reply); 25 face-and-body animations below
// It reads ELYSIA's state from the page (body[data-state], --level, .hud) and never talks to the core.
// Any MMD model works: model.js carries a profile mapping the parts we animate (head, wink, smile, ...) to that
// model's own bone and expression names (written by tools/import_model.py). Missing parts are skipped.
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
// Standard MMD names; a model's own profile (model.js) overrides them.
const STD = {
  bones: { center: "センター", groove: "グルーブ", upper: "上半身", upper2: "上半身2", neck: "首", head: "頭", eyes: "両目",
           shoulder_l: "左肩", shoulder_r: "右肩", arm_l: "左腕", arm_r: "右腕", elbow_l: "左ひじ", elbow_r: "右ひじ",
           wrist_l: "左手首", wrist_r: "右手首", thumb1_r: "右親指１", thumb2_r: "右親指２",
           ...Object.fromEntries([["index", "人指"], ["middle", "中指"], ["ring", "薬指"], ["little", "小指"]]
             .flatMap(([en, jp]) => [1, 2, 3].map(k => [`${en}${k}_r`, `右${jp}${"１２３"[k - 1]}`]))) },
  morphs: { a: "あ", i: "い", u: "う", e: "え", o: "お", blink: "まばたき", wink: "ウィンク", wink_r: "ウィンク右", laugh: "笑い",
            smile: "口角上げ", joy: "喜び", blush: "照れ", shy: "照れ", sparkle: "星目", heart: "はぁと", surprised: "びっくり",
            smug: "にやり", troubled: "困る", sad: "悲しい", angry: "怒り", pout: "ω", half_eyes: "じと目" },
  // right-arm pose that brings the index finger to the cheek (found by a numeric search for the first model)
  cheek_pose: { arm: [-2, 1.29, -1.09], elbow: [-1.01, 2.39, -.69], wrist: [-.61, .38, .62], curl: 1.1 },
  framing: { head_margin: 4.2, bottom: .56 },
  // click to interact: sizes in model units around the head and wrist bones (tune per model in model.js)
  // head: above `crown`; cheek (face): within `face_w` sideways, `face_low`..`face_top` up; hair: hair materials
  // (matched by `hair`, a regex on material names) anywhere, plus anything else within `around` of her head.
  hit: { crown: 1.7, face_w: .95, face_low: -.4, face_top: 1.5, around: 2.6, hand_r: 1.1,
         hair: "髪|髮|发|hair|ヘア|頭紗|头纱" },
  // family friendly physics: `still` parts (regex on physics-body or spring-bone names) follow the body and never
  // jiggle; `calm` parts (hair, veils) swing slowly, with at least `calm_damping` (0..1, higher = calmer).
  physics: { still: "胸(?!飾)|おっぱい|乳|breast|bust|oppai", calm: "髪|髮|发|刘海|頭紗|头纱|紗|hair|ヘア|bang|veil",
             calm_damping: .9 },
};
// VRM models (ADR 0026) have standard humanoid bones and expressions, so this one map fits every VRM.
const IS_VRM = !!MODEL && (MODEL.format === "vrm" || /\.vrm$/i.test(MODEL.file || ""));
const VRM_STD = {
  bones: { center: "hips", upper: "spine", upper2: "chest", neck: "neck", head: "head",
           shoulder_l: "leftShoulder", shoulder_r: "rightShoulder", arm_l: "leftUpperArm", arm_r: "rightUpperArm",
           elbow_l: "leftLowerArm", elbow_r: "rightLowerArm", wrist_l: "leftHand", wrist_r: "rightHand",
           thumb1_r: "rightThumbProximal", thumb2_r: "rightThumbDistal",
           ...Object.fromEntries(["index", "middle", "ring", "little"].flatMap((f) =>
             [["Proximal", 1], ["Intermediate", 2], ["Distal", 3]].map(([j, k]) => [`${f}${k}_r`, `right${f[0].toUpperCase()}${f.slice(1)}${j}`]))) },
  morphs: { a: "aa", i: "ih", u: "ou", e: "ee", o: "oh", blink: "blink", wink: "blinkLeft", wink_r: "blinkRight",
            laugh: "happy", joy: "happy", smile: "relaxed", surprised: "surprised", sad: "sad", troubled: "sad",
            angry: "angry", pout: "angry" },
  rest: { arm_l: [0, 0, -.7], arm_r: [0, 0, .7] },   // VRM stands in a T-pose: lower the arms to MMD's A-pose
  // right-arm poses found by the same numeric search, on a VRM 1.0 sample (any VRM shares the bone axes)
  cheek_pose: { arm: [-1.29, .89, .07], elbow: [-.86, .54, 1.87], wrist: [-.51, .07, .49], curl: 1.1 },
  wave_pose: { arm: [1.96, -1.84, -1.83], elbow: [-.69, 3.73, -.3], wrist: [0, 0, 0] },
};
if (IS_VRM) Object.assign(STD, { bones: VRM_STD.bones, morphs: VRM_STD.morphs, rest: VRM_STD.rest,
                                 cheek_pose: VRM_STD.cheek_pose, wave_pose: VRM_STD.wave_pose });
const PROFILE = { ...STD, ...(MODEL && MODEL.profile || {}) };
for (const k of ["bones", "morphs", "cheek_pose", "framing", "hit", "rest"]) PROFILE[k] = { ...STD[k], ...(MODEL?.profile?.[k] || {}) };
const CHEEK = PROFILE.cheek_pose;
// right hand raised beside her face, palm out, for a wave; the wrist wags (numeric search on the first model)
const WAVE = { arm: [3.39, .32, -1.76], elbow: [.1, 3.08, -.9], wrist: [0, 0, 0], ...(PROFILE.wave_pose || {}) };

// Emotions (same names as core/elysia/emotions.py). Each one, for `dur` seconds: face = expression weights,
// and body moves: nod, tilt (head roll), cheek (finger to cheek), wave, bounce, shake (head), back (lean back),
// lean (lean in), away (look away), droop (head down), chin (chin up), sway (head and shoulders), up (look up).
// bounce: a happy head bob (she never hops; family friendly). bow: a small polite bow from the waist.
const EMOTES = {
  smile:     { dur: 1.6, face: { smile: .7, joy: .25 }, tilt: .08 },
  happy:     { dur: 1.8, face: { laugh: .85, smile: .7, joy: .5 }, tilt: .18, bounce: .35 },
  laugh:     { dur: 2.0, face: { laugh: 1, joy: .8, a: .45 }, back: .5, bounce: .6 },
  wink:      { dur: 1.2, face: { wink: 1, smug: .35, blush: .3, smile: .4 }, tilt: .1 },
  excited:   { dur: 1.8, face: { sparkle: 1, joy: .8, smile: .6 }, bounce: 1 },
  love:      { dur: 2.4, face: { heart: 1, blush: .6, smile: .6 }, sway: 1, tilt: .12 },
  blush:     { dur: 2.2, face: { blush: 1, shy: .5, smile: .35 }, away: .5 },
  shy:       { dur: 2.4, face: { shy: 1, blush: .7 }, away: 1, droop: .3 },
  playful:   { dur: 1.8, face: { smug: .8, wink: 1, smile: .3 }, tilt: -.15, lean: .5 },
  proud:     { dur: 2.0, face: { smile: .6, laugh: .6 }, chin: 1 },
  surprised: { dur: 1.4, face: { surprised: 1, o: .55 }, back: 1 },
  curious:   { dur: 2.0, face: { surprised: .3, smile: .25 }, tilt: .25, lean: 1 },
  thinking:  { dur: 2.6, face: { troubled: .3 }, up: 1, cheek: .85 },
  cheek:     { dur: 2.6, face: { blush: .8, smile: .4 }, cheek: 1, tilt: -.14 },
  pout:      { dur: 2.0, face: { pout: 1, troubled: .4, angry: .25 }, away: .6 },
  sad:       { dur: 2.6, face: { sad: 1, troubled: .5 }, droop: 1 },
  sorry:     { dur: 2.2, face: { troubled: .8, sad: .3 }, droop: .5, nod: .6 },
  worried:   { dur: 2.2, face: { troubled: .9 }, tilt: .1, lean: .3 },
  sleepy:    { dur: 3.0, face: { blink: .62, smile: .2 }, tilt: .25, droop: .4 },
  wave:      { dur: 2.4, face: { smile: .7, joy: .5 }, wave: 1 },
  nod:       { dur: 1.0, face: { smile: .4 }, nod: 1 },
  no:        { dur: 1.6, face: { troubled: .45, smile: .15 }, shake: 1, tilt: .05 },
  confused:  { dur: 2.0, face: { troubled: .6, surprised: .2, u: .3 }, tilt: .3, lean: .3 },
  thanks:    { dur: 2.0, face: { laugh: .5, smile: .7 }, bow: 1 },
  relieved:  { dur: 2.4, face: { blink: .75, smile: .55 }, back: .3, droop: .3 },
};
window.ELYSIA_EMOTES = Object.keys(EMOTES);   // for the page's test key and gallery.html
window.ELYSIA_EMOTE_SECONDS = Object.fromEntries(Object.entries(EMOTES).map(([n, e]) => [n, e.dur]));
const FACE_KEYS = [...new Set(Object.values(EMOTES).flatMap(e => Object.keys(e.face)))];
const noise = (t, seed) => Math.sin(t * 1.3 + seed) * .5 + Math.sin(t * .71 + seed * 2.1) * .3 + Math.sin(t * 2.3 + seed * .7) * .2;

// Physics, family friendly (see PROFILE.physics): applied once, before the model's physics starts.
const PHYS = { still: "", calm: "", calm_damping: .9, ...(PROFILE.physics || {}) };
const nameTest = (re) => re ? ((n) => new RegExp(re, "i").test(n || "")) : () => false;
function tamePhysics(bodies) {          // MMD rigid bodies: type 0 follows its bone, 1-2 are simulated
  const still = nameTest(PHYS.still), calm = nameTest(PHYS.calm);
  for (const b of bodies) {
    if (b.type !== 0 && still(b.name)) b.type = 0;
    else if (b.type !== 0 && calm(b.name)) {
      b.positionDamping = Math.max(b.positionDamping, PHYS.calm_damping);
      b.rotationDamping = Math.max(b.rotationDamping, PHYS.calm_damping);
    }
  }
}
function tameSprings(manager) {         // VRM spring bones: stiffer and slower, chest springs held still
  const still = nameTest(PHYS.still);
  for (const j of manager?.joints || []) {
    const s = j.settings, name = j.bone?.name;
    if (still(name)) { s.stiffness = Math.max(s.stiffness, 4); s.dragForce = 1; continue; }
    s.stiffness = Math.max(s.stiffness * 1.5, .5);
    s.dragForce = Math.max(s.dragForce, .6);
  }
}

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
      const physics = IS_VRM ? false : await loadAmmo();   // VRM brings its own spring-bone physics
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

      if (IS_VRM) {
        const [{ GLTFLoader }, VRM] = await Promise.all([import("three/addons/loaders/GLTFLoader.js"), import("@pixiv/three-vrm")]);
        const loader = new GLTFLoader();
        loader.register((parser) => new VRM.VRMLoaderPlugin(parser));
        const gltf = await loader.loadAsync(BASE + MODEL.file);
        const vrm = this.vrm = gltf.userData.vrm;
        if (!vrm) throw new Error("not a VRM file");
        VRM.VRMUtils.removeUnnecessaryVertices(gltf.scene);
        VRM.VRMUtils.combineSkeletons?.(gltf.scene);
        VRM.VRMUtils.rotateVRM0(vrm);                       // VRM 0.x faces away; turn it to the camera like VRM 1.0
        vrm.scene.traverse((o) => { o.frustumCulled = false; });
        this.VRMUtils = VRM.VRMUtils;
        tameSprings(vrm.springBoneManager);
        this.mesh = vrm.scene;
        scene.add(vrm.scene);
        vrm.update(0);
      } else {
        const mesh = this.mesh = await new MMDLoader().loadAsync(BASE + MODEL.file);
        scene.add(mesh);
        tamePhysics(mesh.geometry.userData.MMD?.rigidBodies || []);
        this.helper = new MMDAnimationHelper({ afterglow: 2 });
        this.helper.add(mesh, { physics, warmup: 90 });
      }
      this.physics = physics;
      // model units: MMD models are ~20 units tall with the head bone near 18; VRM is in metres
      const hb = this.boneNode(PROFILE.bones.head);
      this.U = IS_VRM && hb ? hb.getWorldPosition(new THREE.Vector3()).y / 18 : 1;
      this.camera.near = this.U; this.camera.far = 400 * this.U;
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

  boneNode(name) {                  // a bone by the model's own name (MMD) or by its humanoid name (VRM)
    if (!name) return null;
    if (this.vrm) return this.vrm.humanoid.getNormalizedBoneNode(name) || null;
    return this.mesh.skeleton.getBoneByName(name) || null;
  }

  frame() {                         // half-body shot: waist to just above the head, measured from her bones
    const head = this.boneNode(PROFILE.bones.head);
    const top = head ? head.getWorldPosition(new THREE.Vector3()).y + PROFILE.framing.head_margin * this.U : 22;
    const bottom = top * PROFILE.framing.bottom;
    const h = top - bottom, cy = bottom + h * .5;
    const fov = THREE.MathUtils.degToRad(this.camera.fov);
    this.camera.aspect = innerWidth / innerHeight;
    this.camera.position.set(0, cy + h * .04, (h * .5) / Math.tan(fov / 2));
    this.camera.lookAt(0, cy, 0);
    this.camera.updateProjectionMatrix();
  }

  rig() {                           // bones and morphs we drive; rest poses kept so every frame is absolute
    this.b = {};
    const e = new THREE.Euler();
    for (const [part, n] of Object.entries(PROFILE.bones)) {       // parts by role, whatever the model calls them
      const b = this.boneNode(n);
      if (!b) continue;
      const q = b.quaternion.clone(), r = PROFILE.rest?.[part];
      if (r) q.multiply(new THREE.Quaternion().setFromEuler(e.set(r[0], r[1], r[2], "YXZ")));
      this.b[part] = { bone: b, q, p: b.position.clone() };
    }
    if (this.vrm) {                   // VRM: expressions by name, through its expression manager
      const em = this.vrm.expressionManager;
      this.m = (part) => { const n = PROFILE.morphs[part]; return n && em?.getExpression(n) ? n : null; };
      this.applyMorph = (key, v) => em.setValue(key, v);
    } else {                          // MMD: morph targets by index
      const dict = this.mesh.morphTargetDictionary;
      const look = (n) => n == null ? null : dict[n] ?? dict[n + " "] ?? dict[n.trim()] ?? null;
      this.m = (part) => look(PROFILE.morphs[part]);
      this.applyMorph = (key, v) => { this.mesh.morphTargetInfluences[key] = v; };
    }
    this.morph = {};                // current eased weights
    this.vowel = "a"; this.nextVowel = 0; this.blinkAt = 1.5; this.blinkT = -1;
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

  setMorph(part, target, rate, dt) {   // two parts can share one morph (blush = shy): the larger wins this frame
    const i = this.m(part); if (i === null) return;
    const v = ease(this.morph[part] ?? 0, target, rate, dt);
    this.morph[part] = v;
    const cur = this.frameMorph[i] ?? 0;
    this.frameMorph[i] = Math.max(cur, v);
    this.applyMorph(i, clamp(this.frameMorph[i], 0, 1));
  }

  // ---- emotions: from the core (her emotion tags), or small random flourishes while she talks or idles ----
  play(name, t, fromCore = false) {   // t omitted: starts on the next frame
    if (!EMOTES[name]) return;
    this.gesture = { name, t0: t ?? null, dur: EMOTES[name].dur, ...EMOTES[name] };
    this.lastGesture = name;
    if (fromCore) this.nextGesture = (this.now ?? 0) + EMOTES[name].dur + 3;   // let her own feeling breathe
  }

  pickGesture(t, st) {
    if (this.gesture && this.gesture.t0 !== null && t - this.gesture.t0 > this.gesture.dur) this.gesture = null;
    if (this.gesture || t < this.nextGesture) return;
    const pool = st === "speaking" ? ["wink", "cheek", "happy", "nod", "playful", "smile", "wink"]
               : st === "idle" ? ["wink", "smile", "cheek"] : [];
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
    this.frameMorph = {};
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
    const E = Number.isFinite(env) ? env : 0;
    const M = (k) => (gs && gs[k] ? gs[k] * E : 0);             // how much of a body move, right now
    const wob = (f) => Math.sin(gp * Math.PI * f);              // oscillation over the gesture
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

    // family friendly: she never hops and her hips stay nearly still; joy shows in her face, head and shoulders
    const swayE = M("sway") * wob(2);                           // love: a slow sway of the head and shoulders
    const c = this.b.center;
    if (c) c.bone.position.copy(c.p).add(new THREE.Vector3(sway * .04, breath * .03 - this.lean * .6, 0).multiplyScalar(this.U));
    this.pose("groove", 0, sway * .015, sway * .004);
    const bodyPitch = M("lean") * .08 - M("back") * .09 + M("droop") * .05 - M("chin") * .03 + M("bow") * .16;
    this.pose("upper", breath * .012 + this.lean + bow + bodyPitch, -this.look.x * .12, -sway * .015 + swayE * .03);
    this.pose("upper2", breath * .01 + M("back") * -.04, -this.look.x * .1, 0);
    const gNod = M("nod") * wob(4) * .12 + M("bounce") * wob(4) * .05;   // "bounce": a happy little head bob
    const gTilt = M("tilt") * 1.2 + (gs && gs.cheek ? -.14 * M("cheek") : 0);       // cheek: lean into her hand
    const gPitch = gNod + M("droop") * .22 - M("chin") * .14 - M("up") * .18 + M("away") * .1 + M("bow") * .12;
    const gYaw = M("away") * .35 + M("shake") * wob(6) * .25 + M("up") * .15;
    this.pose("neck", this.look.y * .25 + nod + gPitch * .45, -this.look.x * .3 + gYaw * .4, this.tilt * .4 + gTilt * .4);
    this.pose("head", this.look.y * .35 + nod * .6 + gPitch * .55, -this.look.x * .4 - M("cheek") * .06 + gYaw * .6,
              this.tilt * .6 + gTilt * .6 + noise(t * .3, 3) * .02);
    this.pose("eyes", this.look.y * .12 - M("up") * .15 + M("away") * .1, -this.look.x * .18 + M("away") * .25, 0);

    // arms rest by her sides and swing a little; a soft gesture while she talks
    const g = talk * .5 + (st === "speaking" ? Math.max(0, noise(t * .8, 5)) * .12 : 0);
    const shrug = M("droop") * .06 + M("shy") * .04 - M("chin") * .03;
    this.pose("shoulder_l", 0, 0, -.04 + shrug);
    this.pose("shoulder_r", 0, 0, .04 - shrug);
    this.pose("arm_l", sway * .03, -.1, -.62 + breath * .015 + g * .15);
    const ch = M("cheek"), wv = M("wave");    // right hand: to her cheek (index finger out), or up to wave
    const rest = { arm: [-sway * .03, .1, .62 - breath * .015 - g * .25], elbow: [0, .25 + g * .6, 0], wrist: [0, 0, -.08 - g * .2] };
    const W = this.wavePose || WAVE;
    const wave = { arm: W.arm, elbow: W.elbow, wrist: [W.wrist[0], W.wrist[1], W.wrist[2] + Math.sin(t * 11) * .35] };
    const target = wv > ch ? wave : CHEEK, w = Math.max(ch, wv);
    this.poseMix("arm_r", rest.arm, target.arm, w);
    this.pose("elbow_l", 0, -.25 - g * .3, 0);
    this.poseMix("elbow_r", rest.elbow, target.elbow, w);
    this.pose("wrist_l", 0, 0, .08);
    this.poseMix("wrist_r", rest.wrist, target.wrist, w);
    for (const f of ["middle", "ring", "little"]) for (const k of [1, 2, 3]) this.pose(`${f}${k}_r`, 0, 0, ch * CHEEK.curl);
    for (const k of [1, 2]) this.pose(`thumb${k}_r`, 0, ch * .5, 0);

    // mouth: vowel shapes follow the voice level
    if (talk > .06 && t > this.nextVowel) {
      const vowels = ["a", "a", "i", "u", "e", "o"];
      this.vowel = vowels[(Math.random() * vowels.length) | 0];
      this.nextVowel = t + .07 + Math.random() * .08;
    }
    this.mouth = ease(this.mouth, clamp(talk * 1.5, 0, .9), 18, dt);
    const face = {};                       // the emotion's expression, faded in and out
    if (gs) for (const [k, v] of Object.entries(gs.face)) face[k] = v * E;
    for (const v of ["a", "i", "u", "e", "o"]) this.setMorph(v, Math.max(v === this.vowel ? this.mouth : 0, face[v] || 0), 20, dt);

    // blinking: every 2-6 s, sometimes twice
    if (this.blinkT < 0 && t > this.blinkAt) this.blinkT = 0;
    let blink = 0;
    if (this.blinkT >= 0) {
      this.blinkT += dt;
      blink = Math.sin(clamp(this.blinkT / .16, 0, 1) * Math.PI);
      if (this.blinkT > .16) { this.blinkT = -1; this.blinkAt = t + (Math.random() < .2 ? .18 : 2 + Math.random() * 4); }
    }
    const eyesBusy = Math.max(face.wink || 0, face.laugh || 0, face.half_eyes || 0);
    const i = this.m("blink");
    if (i !== null) this.applyMorph(i, Math.max(st === "error" ? .35 : blink * (1 - eyesBusy), face.blink || 0));

    // expression: a base per state, with the emotion on top
    const base = {
      smile: st === "speaking" ? .45 : st === "idle" ? .3 : st === "listening" ? .2 : 0,
      joy: st === "speaking" ? .3 : 0,
      troubled: st === "thinking" ? .35 : st === "error" ? .6 : 0,
      sad: st === "error" ? .4 : 0,
      shy: st === "listening" ? .25 : 0,
    };
    for (const k of new Set([...FACE_KEYS, ...Object.keys(base)])) {
      if (["a", "i", "u", "e", "o", "blink"].includes(k)) continue;
      this.setMorph(k, Math.max(base[k] || 0, face[k] || 0), k === "wink" ? 14 : 8, dt);
    }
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
    if (this.vrm) this.vrm.update(step);   // VRM: bones, expressions and spring-bone physics
    else this.helper.update(step);         // MMD: physics for hair and dress (no-op without Ammo)
    this.renderer.render(this.scene, this.camera);
  }

  // Which part of her a click landed on: "head", "hair", "cheek", "hands", or null (body, dress, empty space).
  // Only these four parts react (keeps it SFW); anything else is a normal click that talks to her.
  hitArea(clientX, clientY) {
    if (!this.running || !this.mesh) return null;
    const r = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2((clientX - r.left) / r.width * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1);
    (this.ray ??= new THREE.Raycaster()).setFromCamera(ndc, this.camera);
    const hit = this.ray.intersectObject(this.mesh, !!this.vrm)[0];
    if (!hit) return null;
    const mats = [].concat(hit.object.material);
    const mat = mats[hit.face?.materialIndex ?? 0] ?? mats[0];
    return this.classify(hit.point, mat?.name || "");
  }

  classify(p, material = "") {
    const H = PROFILE.hit, U = this.U, at = (part) => this.b[part]?.bone.getWorldPosition(new THREE.Vector3());
    for (const w of [at("wrist_l"), at("wrist_r")]) if (w && w.distanceTo(p) < H.hand_r * U) return "hands";
    const bone = this.b.head?.bone;
    if (!bone) return null;
    // in the head bone's own frame, so the zones turn and tilt with her head (she faces +z, model units)
    const d = bone.worldToLocal(p.clone()).divideScalar(U);
    const hair = !!H.hair && new RegExp(H.hair, "i").test(material);
    if (d.y > H.crown && Math.abs(d.x) < H.around) return "head";                  // top of her head: a pat
    // the face zone wins over hair: hair cards are partly transparent, and a ray hits their invisible parts too
    if (d.y > H.face_low && d.y < H.face_top && Math.abs(d.x) < H.face_w && d.z > -.1) return "cheek";
    if (hair || (d.y > H.face_low && Math.abs(d.x) < H.around)) return "hair";
    return null;                                        // body, dress: a normal click
  }

  stop() {                              // free everything: GPU textures, buffers, the WebGL context
    this.running = false;
    removeEventListener("pointermove", this.onPointer);
    if (this.onResize) removeEventListener("resize", this.onResize);
    if (this.vrm) {
      this.VRMUtils?.deepDispose(this.vrm.scene);
    } else if (this.mesh) {
      try { this.helper?.remove(this.mesh); } catch { /* helper may not have it */ }
      this.mesh.geometry.dispose();
      for (const m of [].concat(this.mesh.material)) {
        for (const k of ["map", "matcap", "gradientMap", "envMap", "alphaMap"]) m[k]?.dispose?.();
        m.dispose();
      }
    }
    if (this.renderer) { this.renderer.dispose(); this.renderer.forceContextLoss(); this.renderer.domElement.remove(); }
    this.mesh = this.vrm = this.scene = this.helper = this.renderer = null;
    body.classList.remove("figure-ready");
  }
}

const figure = new Figure();
addEventListener("elysia:subtitle", (e) => { if (e.detail.who === "elysia" && figure.mesh) figure.heard(e.detail.text, e.detail.turn); });
addEventListener("elysia:emote", (e) => { if (figure.mesh) figure.play(e.detail.name, undefined, true); });
if (new URLSearchParams(location.search).has("debug")) window.__figure = figure;
window.elysiaHitArea = (x, y) => figure.hitArea(x, y);   // the page asks this on a click (click to interact)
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
