// Tiffin Genie: an original 3D mascot drawn entirely in code (no model file to download).
// Usage:
//   const genie = createGenie(THREE, canvas, { onError })
//   genie.setState("idle" | "listening" | "thinking" | "asking" | "confirmed" | "refused")
//   genie.setTicket({ title: "Chaat Hub 1", total: 343 })
//   genie.setApart(0 to 1)   the tins float apart and show the food
//   genie.setView({ x, y, zoom, turn, peanut })   used by the scroll story
//   genie.destroy()
import { createFood } from "./food3d.js";

export function createGenie(THREE, canvas, options = {}) {
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  } catch (error) {
    options.onError?.(error); // no WebGL: the page shows its normal 2D look
    return null;
  }
  const still = options.still ?? matchMedia("(prefers-reduced-motion: reduce)").matches;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 1, 0.1, 50);
  camera.position.set(0, 0.1, 11.6); camera.lookAt(0, -0.32, 0);

  // Soft studio reflections, so the steel looks like steel.
  const room = new THREE.Scene();
  room.background = new THREE.Color(0x6b645d);
  const panel = (x, y, z, w, h, power) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h),
      new THREE.MeshBasicMaterial({ color: new THREE.Color(power, power, power), side: THREE.DoubleSide }));
    m.position.set(x, y, z); m.lookAt(0, 0, 0); room.add(m);
  };
  panel(-6, 3, 4, 3, 8, 5); panel(6, 2, 3, 2, 8, 3); panel(0, 8, 0, 8, 8, 4); panel(0, -6, 0, 12, 12, 0.35); panel(3, 0, 8, 1.2, 6, 0.12); panel(-2.6, 0, 8, 0.7, 6, 0.15); panel(-8, 0, -2, 2, 8, 0.1);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const env = pmrem.fromScene(room, 0.03);
  scene.environment = env.texture;
  const key = new THREE.DirectionalLight(0xfff3dc, 1.6); key.position.set(-3, 5, 6); scene.add(key);
  const flame = new THREE.DirectionalLight(0xff8a1e, 2.6); flame.position.set(5, 1, -4); scene.add(flame); // warm edge light, so steel stands out from black
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
  key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.radius = 5; key.shadow.normalBias = 0.03; key.shadow.bias = -0.0002;
  Object.assign(key.shadow.camera, { left: -5, right: 5, top: 5, bottom: -5, near: 1, far: 20 }); key.shadow.camera.updateProjectionMatrix(); scene.add(key.target);

  const mat = (color, metalness, roughness) => new THREE.MeshStandardMaterial({ color, metalness, roughness });
  const steel = mat(0xd9dfdc, 1, 0.24), rim = mat(0xeef2f0, 1, 0.14), dark = mat(0x14100c, 0, 0.3);
  const turmeric = mat(0xf6e3c2, 0, 0.42), leaf = new THREE.MeshPhysicalMaterial({ color: 0xff7a08, roughness: 0.42, clearcoat: 1, clearcoatRoughness: 0.12 }), chilli = mat(0xd9695f, 0, 0.8);
  const crust = mat(0xc98232, 0, 0.7), syrup = mat(0x7a3413, 0.05, 0.22), rice = mat(0xfff1cf, 0, 0.7), saffron = mat(0xf2a01d, 0, 0.6), herb = mat(0x4d9a3a, 0, 0.6);

  const root = new THREE.Group(); scene.add(root);
  const mesh = (geometry, material, parent, x = 0, y = 0, z = 0) => {
    const m = new THREE.Mesh(geometry, material); m.position.set(x, y, z); parent.add(m); return m;
  };

  // One round steel tin with soft edges.
  const tin = (r, h) => {
    const c = 0.11, p = [[0, -h / 2]];
    for (let i = 0; i <= 6; i++) { const a = -Math.PI / 2 + (i / 6) * Math.PI / 2; p.push([r - c + Math.cos(a) * c, -h / 2 + c + Math.sin(a) * c]); }
    for (let i = 0; i <= 6; i++) { const a = (i / 6) * Math.PI / 2; p.push([r - c + Math.cos(a) * c, h / 2 - c + Math.sin(a) * c]); }
    p.push([0, h / 2]);
    return new THREE.LatheGeometry(p.map(([x, y]) => new THREE.Vector2(x, y)), 64);
  };
  const tier = (r, h, y) => {
    const g = new THREE.Group(); g.position.y = y; root.add(g);
    mesh(tin(r, h), steel, g);
    mesh(new THREE.TorusGeometry(r - 0.005, 0.035, 12, 64), rim, g, 0, h / 2 - 0.09).rotation.x = Math.PI / 2;
    return g;
  };
  let apart = 0, apartGoal = 0; // 0 = stacked, 1 = the tins float apart
  const low = tier(0.92, 0.6, -1.12), mid = tier(1.02, 0.6, -0.5), head = tier(1.16, 1.3, 0.47);
  for (const [g, r] of [[low, 0.92], [mid, 1.02]]) { // small clasps, so you can see the tins turn
    for (const a of [0, Math.PI]) {
      const c = mesh(new THREE.BoxGeometry(0.2, 0.26, 0.09), leaf, g, Math.sin(a) * (r + 0.01), 0, Math.cos(a) * (r + 0.01)); c.rotation.y = a;
    }
  }
  // Lid with a knob, and the carrying handle.
  const lid = new THREE.Group(); lid.position.y = 1.12; root.add(lid);
  const dome = mesh(new THREE.SphereGeometry(1.14, 64, 24, 0, Math.PI * 2, 0, Math.PI / 2), leaf, lid); dome.scale.y = 0.42;
  mesh(new THREE.TorusGeometry(1.14, 0.05, 12, 64), rim, lid).rotation.x = Math.PI / 2;
  mesh(new THREE.SphereGeometry(0.17, 24, 24), turmeric, lid, 0, 0.6);
  mesh(new THREE.CylinderGeometry(0.07, 0.1, 0.14, 20), rim, lid, 0, 0.47);

  // Food in each tin. You see it when the tins come apart on the start page.
  const tray = (g, y) => { const t = new THREE.Group(); t.position.y = y; g.add(t); return t; };
  const sweets = tray(low, 0.3), biryani = tray(mid, 0.3), samosas = tray(head, 0.64);
  [[0, 0.02], [0.44, 0.1], [-0.42, 0.18], [0.16, 0.48], [-0.2, -0.42], [0.36, -0.36]].forEach(([x, z]) => mesh(new THREE.SphereGeometry(0.23, 24, 24), syrup, sweets, x, 0.13, z));
  const seeded = (i) => { const v = Math.sin(i * 127.1 + 3.7) * 43758.5453; return v - Math.floor(v); }; // same rice every time
  const mound = mesh(new THREE.SphereGeometry(0.8, 40, 20, 0, Math.PI * 2, 0, Math.PI / 2), rice, biryani); mound.scale.y = 0.42;
  const grains = (count, material, offset, long) => {
    const many = new THREE.InstancedMesh(new THREE.CapsuleGeometry(0.02, long, 4, 8), material, count), one = new THREE.Object3D();
    for (let i = 0; i < count; i++) {
      const a = seeded(i + offset) * 6.283, d = Math.sqrt(seeded(i + offset + 500)) * 0.78;
      one.position.set(Math.cos(a) * d, 0.336 * Math.sqrt(1 - (d / 0.8) ** 2) + 0.015, Math.sin(a) * d);
      one.rotation.set(seeded(i + offset + 90) * 1.2 + 1, seeded(i + offset + 40) * 6.283, 0); one.updateMatrix(); many.setMatrixAt(i, one.matrix);
    }
    biryani.add(many);
  };
  grains(240, rice, 1, 0.09); grains(90, saffron, 2000, 0.09); grains(26, herb, 4000, 0.05);
  [[0.05, 0.28, 0.4], [-0.42, -0.12, 1.4], [0.44, -0.16, 2.6]].forEach(([x, z, turn]) => {
    const s = mesh(new THREE.ConeGeometry(0.36, 0.42, 3), crust, samosas, x, 0.18, z); s.rotation.y = turn;
  });

  // Face.
  const face = new THREE.Group(); head.add(face);
  const onFace = (x, y, lift = 0) => { const r = 1.16 + lift; return [x, y, Math.sqrt(r * r - x * x)]; };
  const eyes = [-0.36, 0.36].map((x) => {
    const e = new THREE.Group(); e.position.set(...onFace(x, 0.1)); e.rotation.y = Math.asin(x / 1.16); face.add(e);
    const ball = mesh(new THREE.SphereGeometry(0.15, 28, 28), dark, e); ball.scale.set(0.82, 1.25, 0.35);
    mesh(new THREE.SphereGeometry(0.042, 14, 14), new THREE.MeshBasicMaterial({ color: 0xffffff }), e, 0.04, 0.08, 0.05);
    return e;
  });
  const brows = [-0.36, 0.36].map((x) => {
    const b = mesh(new THREE.CapsuleGeometry(0.032, 0.2, 6, 12), dark, face, ...onFace(x, 0.42, 0.01)); b.rotation.set(0, Math.asin(x / 1.16), Math.PI / 2); return b;
  });
  [-0.66, 0.66].forEach((x) => { const c = mesh(new THREE.SphereGeometry(0.12, 20, 20), chilli, face, ...onFace(x, -0.17)); c.scale.set(1, 0.65, 0.16); c.rotation.y = Math.asin(x / 1.16); });
  const smile = mesh(new THREE.TorusGeometry(0.17, 0.034, 12, 32, Math.PI), dark, face, 0, -0.16, 1.165); smile.rotation.z = Math.PI;
  const oh = mesh(new THREE.SphereGeometry(0.085, 20, 20), dark, face, 0, -0.24, 1.155); oh.scale.z = 0.3;

  // The genie's tail: a soft ribbon of turmeric, reshaped every frame.
  const RINGS = 30, SIDES = 18, tailGeometry = new THREE.BufferGeometry();
  const tailPoints = new Float32Array((RINGS + 1) * (SIDES + 1) * 3), faces = [];
  for (let i = 0; i < RINGS; i++) for (let j = 0; j < SIDES; j++) {
    const a = i * (SIDES + 1) + j, b = a + SIDES + 1; faces.push(a, a + 1, b, b, a + 1, b + 1);
  }
  tailGeometry.setIndex(faces); tailGeometry.setAttribute("position", new THREE.BufferAttribute(tailPoints, 3));
  const tail = mesh(tailGeometry, leaf, root, 0, -1.36); tail.frustumCulled = false;
  const shapeTail = (time) => {
    let n = 0;
    for (let i = 0; i <= RINGS; i++) {
      const t = i / RINGS, sway = Math.sin(time * 1.6 - t * 4) * 0.13 * t - Math.sin(t * 6.4) * 0.5 * t - t * t * 0.1, r = 0.72 * Math.pow(1 - t, 1.35) + 0.075 * (1 - Math.pow(t, 6));
      for (let j = 0; j <= SIDES; j++) {
        const a = (j / SIDES) * Math.PI * 2;
        tailPoints[n++] = sway + Math.cos(a) * r; tailPoints[n++] = -t * 1.5 + Math.pow(t, 6) * 0.14; tailPoints[n++] = Math.sin(a) * r;
      }
    }
    tailGeometry.attributes.position.needsUpdate = true; tailGeometry.computeVertexNormals();
  };

  // Floating mitts.
  const hands = [-1, 1].map((side) => {
    const g = new THREE.Group(); root.add(g);
    const palm = mesh(new THREE.SphereGeometry(0.27, 28, 28), leaf, g); palm.scale.set(1, 1.12, 0.7);
    const thumb = mesh(new THREE.CapsuleGeometry(0.085, 0.12, 8, 16), leaf, g, -side * 0.22, 0.09, 0.05); thumb.rotation.z = side * 0.9;
    const cuff = mesh(new THREE.TorusGeometry(0.17, 0.065, 12, 28), turmeric, g, 0, -0.27); cuff.rotation.x = Math.PI / 2;
    return g;
  });

  // The paper ticket, drawn on a small canvas.
  const paper = document.createElement("canvas"); paper.width = 384; paper.height = 480;
  const paperTexture = new THREE.CanvasTexture(paper); paperTexture.colorSpace = THREE.SRGBColorSpace; paperTexture.anisotropy = 4;
  const ticket = new THREE.Group(); root.add(ticket);
  mesh(new THREE.PlaneGeometry(1.28, 1.6), new THREE.MeshBasicMaterial({ map: paperTexture, side: THREE.DoubleSide, toneMapped: false }), ticket);
  let slip = { title: "Your order", total: null }, stampText = "";
  const drawTicket = () => {
    const c = paper.getContext("2d");
    c.fillStyle = "#fffefa"; c.fillRect(0, 0, 384, 480);
    c.fillStyle = "#14100c"; c.textAlign = "center"; c.font = "34px 'Courier Prime', monospace";
    c.fillText(String(slip.title).slice(0, 17), 192, 72);
    c.strokeStyle = "#b9afa1"; c.lineWidth = 3; c.setLineDash([10, 8]);
    for (const y of [12, 104, 350, 468]) { c.beginPath(); c.moveTo(y === 104 || y === 350 ? 36 : 0, y); c.lineTo(y === 104 || y === 350 ? 348 : 384, y); c.stroke(); }
    c.setLineDash([]); c.font = "20px 'Courier Prime', monospace";
    (slip.items || []).slice(0, 4).forEach((item, i) => { // the real dishes on this ticket
      const y = 152 + i * 46, name = `${item.quantity} x ${item.name}`;
      c.textAlign = "left"; c.fillText(name.length > 22 ? name.slice(0, 21) + "\u2026" : name, 32, y); c.textAlign = "right"; c.fillText(String(item.line_total), 352, y);
    });
    c.textAlign = "center";
    if (slip.total != null) { c.fillStyle = "#14100c"; c.font = "46px 'Courier Prime', monospace"; c.fillText("\u20B9" + slip.total, 192, 418); }
    if (stampText) {
      const color = stampText === "Confirmed" ? "#14100c" : "#b92a0e";
      c.save(); c.translate(192, 236); c.rotate(-0.2); c.fillStyle = "#fffefa"; c.fillRect(-150, -44, 300, 88);
      c.strokeStyle = c.fillStyle = color; c.lineWidth = 8; c.strokeRect(-150, -44, 300, 88);
      c.font = "bold 46px 'Courier Prime', monospace"; c.textBaseline = "middle"; c.fillText(stampText, 0, 4); c.restore();
    }
    paperTexture.needsUpdate = true;
  };
  drawTicket(); document.fonts?.ready.then(() => { drawTicket(); if (still) draw(0); });

  // Steam, used while thinking.
  const puffs = Array.from({ length: 5 }, () => mesh(new THREE.SphereGeometry(0.13, 16, 16),
    new THREE.MeshStandardMaterial({ color: 0xffffff, transparent: true, opacity: 0, roughness: 1 }), root));

  // The peanut: the start page throws it at the genie, who knocks it away.
  const peanut = new THREE.Group(); scene.add(peanut); peanut.visible = false;
  const shell = [];
  for (let i = 0; i <= 28; i++) { const a = (i / 28) * Math.PI, y = -Math.cos(a) * 0.5; shell.push(new THREE.Vector2(Math.sin(a) ** 0.7 * (0.27 - 0.07 * Math.exp(-((y - 0.03) ** 2) / 0.02) + y * -0.03), y)); }
  const shellShape = new THREE.LatheGeometry(shell, 36), sp = shellShape.attributes.position;
  for (let i = 0; i < sp.count; i++) { // the ridges of a real shell
    const x = sp.getX(i), y = sp.getY(i), z = sp.getZ(i), a = Math.atan2(z, x), k = 1 + 0.035 * Math.sin(a * 9) + 0.025 * Math.sin(y * 40 + a * 2);
    sp.setXYZ(i, x * k, y, z * k);
  }
  shellShape.computeVertexNormals(); mesh(shellShape, mat(0xd9a55c, 0, 0.8), peanut);
  scene.traverse((o) => { if (o.isMesh && !puffs.includes(o)) o.castShadow = o.receiveShadow = true; });

  const food = options.food ? createFood(THREE, scene) : null; // only the start page needs it

  // Where everything goes in each state. The loop glides from one pose to the next.
  const POSES = {
    idle:      { left: [-1.55, -0.65, 0.35, 0.25], right: [1.55, -0.65, 0.35, -0.25], lean: 0, look: 0, tip: 0, lid: 0, ticket: 0, eye: 1, brow: 0, slope: 0, smile: 1, oh: 0 },
    listening: { left: [-1.55, -0.65, 0.35, 0.25], right: [1.5, 0.62, 0.35, -0.35], lean: 0.12, look: -0.16, tip: -0.13, lid: 0, ticket: 0, eye: 1.15, brow: 0.08, slope: 0, smile: 1, oh: 0 },
    thinking:  { left: [-1.5, -0.75, 0.5, 0.3], right: [0.62, -0.42, 1.35, 0.5], lean: -0.05, look: 0.3, tip: 0.07, lid: 0.34, ticket: 0, eye: 0.85, brow: 0.05, slope: 0.18, smile: 0, oh: 0.7 },
    asking:    { left: [-1.12, -1.3, 1.6, -0.1], right: [1.5, 0.05, 0.6, -0.5], lean: 0.05, look: 0, tip: 0.05, lid: 0, ticket: 1, eye: 1.08, brow: 0.09, slope: 0, smile: 1, oh: 0 },
    confirmed: { left: [-1.12, -1.3, 1.6, -0.1], right: [1.55, 0.95, 0.4, -0.3], lean: 0, look: 0, tip: 0, lid: 0.12, ticket: 1, eye: 0.3, brow: 0.12, slope: 0, smile: 1.45, oh: 0 },
    refused:   { left: [-1.12, -1.3, 1.6, -0.1], right: [0.95, 0.1, 1.75, 0], lean: -0.08, look: 0, tip: 0, lid: 0, ticket: 1, eye: 0.8, brow: -0.06, slope: -0.32, smile: 0, oh: 0.45 },
  };
  POSES.block = { ...POSES.refused, left: [-1.6, -0.5, 0.35, 0.35], right: [1.3, 0.72, 1.3, -0.12], ticket: 0, smile: 0, oh: 0.6 }; // refused, without a ticket
  POSES.cheer = { ...POSES.confirmed, ticket: 0, left: [-1.5, 0.95, 0.4, 0.3] }; // happy, when the page itself shows the ticket
  const copy = (p) => ({ ...p, left: [...p.left], right: [...p.right] });
  let state = "idle", now = copy(POSES.idle), since = 0, clock = 0, last = 0, twist = 0, nextBlink = 2, frame = 0, visible = true;
  let baseZ = 11.6, level = 0;
  const view = { x: 0, y: 0, zoom: 1, turn: 0, peanut: 0, hop: 0, pav: { show: 0, apart: 0, aside: 0, pouring: 0, x: 0, y: 0, zoom: 1, turn: 0 } }; // set by the start page while scrolling
  const mouse = { x: 0, y: 0 };

  const layout = () => {
    const w = canvas.clientWidth || 300, h = canvas.clientHeight || 300;
    renderer.setPixelRatio(level ? 1 : Math.min(devicePixelRatio || 1, 2)); renderer.setSize(w, h, false);
    camera.aspect = w / h; baseZ = w / h < 0.92 ? 11.6 * 0.92 / (w / h) : 11.6; camera.updateProjectionMatrix();
  };

  function draw(dt) {
    const goal = POSES[state], k = still ? 1 : 1 - Math.exp(-dt * 7);
    clock += dt; since += dt;
    for (const name in goal) {
      if (Array.isArray(goal[name])) goal[name].forEach((v, i) => { now[name][i] += (v - now[name][i]) * k; });
      else now[name] += (goal[name] - now[name]) * k;
    }
    const jump = (state === "confirmed" || state === "cheer") && since < 0.9 ? Math.sin((since / 0.9) * Math.PI) * 0.55 : 0;
    const spin = (state === "confirmed" || state === "cheer") && since < 0.9 ? (1 - Math.pow(1 - since / 0.9, 3)) * Math.PI * 2 : 0;
    const shake = (state === "refused" || state === "block") && since < 0.9 ? Math.sin(since * 21) * 0.24 * (1 - since / 0.9) : 0;
    root.position.y = 0.1 + Math.sin(clock * 1.7) * 0.07 + jump;
    root.rotation.set(now.lean + mouse.y * 0.07, mouse.x * 0.2 + spin + view.turn, Math.sin(clock * 0.9) * 0.018);
    head.rotation.set(-mouse.y * 0.02, now.look + mouse.x * 0.16 + shake, now.tip);
    lid.rotation.copy(head.rotation);
    apart += (apartGoal - apart) * (still ? 1 : 1 - Math.exp(-dt * 6));
    lid.position.y = 1.12 + now.lid * (0.7 + 0.3 * Math.sin(clock * 6)) + apart * 1.75;
    head.position.y = 0.47 + apart * 0.8; mid.position.y = -0.5 - apart * 0.35; low.position.y = -1.12 - apart * 1.15; tail.position.y = -1.36 - apart * 1.15;
    sweets.visible = biryani.visible = apart > 0.04;
    root.rotation.x += apart * 0.34;
    camera.position.z = (baseZ + apart * 3.4) ; camera.position.y = 0.1; camera.lookAt(0, -0.32, 0);
    const halfHeight = Math.tan(Math.PI / 12) * camera.position.z;
    root.scale.setScalar(view.zoom); root.position.x = view.x * halfHeight * camera.aspect; root.position.y = root.position.y * view.zoom + view.y * halfHeight;
    key.position.set(root.position.x - 3, 5, 6); key.target.position.x = root.position.x;
    root.visible = Math.abs(view.x) < 1.5;
    if (food) {
      food.circle(view.hop, root.position, view.zoom, clock, Math.min(1, camera.aspect * 1.25));
      food.stack({ ...view.pav, x: view.pav.x * halfHeight * camera.aspect, y: view.pav.y * halfHeight }, clock);
    }
    const f = view.peanut; peanut.visible = f > 0.001 && f < 0.999;
    if (peanut.visible) {
      // Drops from above onto the raised hand, then gets thrown back out.
      const inn = Math.min(1, f / 0.5), out = Math.max(0, (f - 0.5) / 0.5), top = halfHeight + 1.2;
      const hitX = root.position.x + 1.3 * view.zoom, hitY = root.position.y + 1.42 * view.zoom;
      peanut.position.set(hitX + (1 - inn) * 0.9 + out * 2.6, out ? hitY + (top - hitY) * (1 - (1 - out) ** 2) * 1.1 : top + (hitY - top) * inn, 1.45 * view.zoom);
      peanut.rotation.set(f * 9, f * 4, 0.9 + f * 14); peanut.scale.setScalar(1.15 * view.zoom);
    }

    // Searching: the tins turn in opposite directions, then settle facing forward.
    if (state === "thinking") twist += dt * 2.4; else twist += (Math.round(twist / Math.PI) * Math.PI - twist) * k;
    low.rotation.y = twist; mid.rotation.y = -twist;

    if (clock > nextBlink + 0.16) nextBlink = clock + 2 + Math.random() * 3;
    const blink = clock > nextBlink ? 0.1 : 1;
    eyes.forEach((e) => { e.scale.y = Math.max(0.08, now.eye * blink); });
    brows.forEach((b, i) => { b.position.y = 0.42 + now.brow; b.rotation.z = Math.PI / 2 + (i ? 1 : -1) * now.slope; });
    smile.scale.setScalar(Math.max(0.001, now.smile)); oh.scale.set(Math.max(0.001, now.oh), Math.max(0.001, now.oh), 0.3);

    const wave = state === "idle" && clock < 3 ? Math.sin(clock * 9) * 0.4 * (1 - clock / 3) : 0;
    [now.left, now.right].forEach((p, i) => {
      hands[i].position.set(p[0], p[1] + Math.sin(clock * 1.7 + 0.8 + i) * 0.06 + (i && wave ? 1.2 * (1 - clock / 3) : 0), p[2]);
      hands[i].rotation.z = p[3] + (i ? wave : 0);
    });
    ticket.visible = now.ticket > 0.03;
    ticket.scale.setScalar(Math.max(0.001, now.ticket));
    ticket.position.set(-1.12, hands[0].position.y + 0.98, 1.5);
    ticket.rotation.set(-0.06, 0.2, 0.05 + Math.sin(clock * 1.3) * 0.02);

    puffs.forEach((p, i) => {
      const t = (clock * 0.55 + i / 5) % 1; p.position.set(Math.sin(i * 2.4 + t * 3) * 0.55, 1.45 + t * 1.1 + apart * 1.75, 0.3); p.scale.setScalar(0.5 + t);
      p.material.opacity += ((state === "thinking" ? (1 - t) * 0.6 : 0) - p.material.opacity) * k;
    });
    shapeTail(clock);
    renderer.render(scene, camera);
  }

  // If this computer is struggling, draw fewer pixels first, then drop the shadows.
  let slow = 0;
  const easeOff = (ms) => {
    slow = ms > 30 ? slow + 1 : Math.max(0, slow - 2);
    if (slow < 25 || level > 1) return;
    slow = 0; level++; if (level === 1) layout(); else key.castShadow = false;
  };
  const loop = (time) => {
    frame = 0; if (!visible || document.hidden) return;
    easeOff(time - last);
    draw(Math.min((time - last) / 1000 || 0, 0.05)); last = time; frame = requestAnimationFrame(loop);
  };
  const wake = () => { if (still) draw(0); else if (!frame) { last = performance.now(); frame = requestAnimationFrame(loop); } };
  const move = (e) => { const b = canvas.getBoundingClientRect();
    mouse.x = Math.max(-1, Math.min(1, (e.clientX - b.left - b.width / 2) / 500)); mouse.y = Math.max(-1, Math.min(1, (e.clientY - b.top - b.height / 2) / 500)); };
  const resize = new ResizeObserver(() => { layout(); if (still) draw(0); }); resize.observe(canvas);
  const seen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; if (visible) wake(); }); seen.observe(canvas);
  if (!still) addEventListener("pointermove", move, { passive: true });
  document.addEventListener("visibilitychange", wake);
  layout(); wake();

  return {
    setState(next) {
      if (!POSES[next]) return;
      state = next; since = 0;
      stampText = next === "confirmed" ? "Confirmed" : next === "refused" ? "Refused" : ""; drawTicket(); wake();
    },
    setTicket(next) { slip = { ...slip, ...next }; drawTicket(); wake(); },
    setApart(amount) { apartGoal = Math.max(0, Math.min(1, amount)); if (still) wake(); },
    setView(next) { Object.assign(view, next); if (still) wake(); }, // x and y go from -1 (edge) to 1 (edge)
    step(dt) { draw(dt); }, // for tests
    destroy() {
      cancelAnimationFrame(frame); visible = false; resize.disconnect(); seen.disconnect();
      removeEventListener("pointermove", move); document.removeEventListener("visibilitychange", wake);
      for (const s of [scene, room]) s.traverse((o) => { o.geometry?.dispose(); o.material?.dispose?.(); });
      paperTexture.dispose(); env.dispose(); pmrem.dispose(); renderer.dispose();
    },
  };
}
