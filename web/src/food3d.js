// The food on the start page, all modelled in code: a vada pav that comes apart in layers,
// and the small dishes that hop around the genie. genie3d.js moves them.
export function createFood(THREE, scene) {
  const std = (color, roughness, extra) => new THREE.MeshPhysicalMaterial({ color, roughness, ...extra });
  const mesh = (geometry, material, parent, x = 0, y = 0, z = 0) => {
    const m = new THREE.Mesh(geometry, material); m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; parent.add(m); return m;
  };
  const wobble = (x, y, z) => Math.sin(x * 3.1 + z * 1.7) * Math.sin(y * 2.9 + x) + 0.5 * Math.sin(x * 7.3 - y * 6.1 + z * 5.7) + 0.3 * Math.sin(z * 13 + x * 11);
  const mix = (a, b, t) => a.clone().lerp(b, Math.max(0, Math.min(1, t)));

  // Take a sphere, push every point with shape(x, y, z), and paint it with paint(x, y, z, noise).
  const sculpt = (detail, shape, paint) => {
    const g = new THREE.SphereGeometry(1, detail, Math.round(detail * 0.7)), p = g.attributes.position, colors = [];
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), y = p.getY(i), z = p.getZ(i), n = wobble(x, y, z), [a, b, c] = shape(x, y, z, n), tint = paint(x, y, z, n);
      p.setXYZ(i, a, b, c); colors.push(tint.r, tint.g, tint.b);
    }
    g.setAttribute("color", new THREE.Float32BufferAttribute(colors, 3)); g.computeVertexNormals(); return g;
  };
  const C = (hex) => new THREE.Color(hex);
  const crust = C(0x7a3206), gold = C(0xc9771f), crumb = C(0xf2d6a2), fried = C(0xcf7a12), dark = C(0x84390a);
  const square = (v, k) => Math.sign(v) * Math.abs(v) ** k; // makes a round bun a little square, like a real pav
  const bread = std(0xffffff, 0.55, { vertexColors: true, clearcoat: 0.55, clearcoatRoughness: 0.3 });

  // ---------- the vada pav ----------
  const pav = new THREE.Group(); scene.add(pav);
  const layer = (y, gap) => { const g = new THREE.Group(); g.userData = { y, gap }; pav.add(g); return g; };
  // From the bottom: bread, fried potato vada, green chutney, red chutney with onion, bread.
  const base = layer(-0.72, -1.25), vada = layer(-0.12, -0.42), green = layer(0.34, -0.28), red = layer(0.46, 0.62), top = layer(0.56, 1.25);
  mesh(sculpt(72, (x, y, z, n) => [square(x, 0.8) * 1.42, Math.max(-0.7, y) * 0.42 * (y > 0 ? 0.5 : 1) + n * 0.008, square(z, 0.8) * 1.3],
    (x, y, z, n) => (y > 0.25 ? crumb : mix(gold, crust, -y * 0.9 + n * 0.12))), bread, base);
  mesh(sculpt(96, (x, y, z, n) => [square(x, 0.8) * 1.45, (y > 0 ? y ** 0.85 * 0.86 : y * 0.12) + n * 0.01, square(z, 0.8) * 1.33],
    (x, y, z, n) => (y < -0.12 ? crumb : mix(gold, crust, y * 1.25 + n * 0.12))), bread, top);
  mesh(sculpt(110, (x, y, z, n) => { const r = 1 + n * 0.035 + Math.sin(x * 23) * Math.sin(y * 21) * Math.sin(z * 25) * 0.035; return [x * r * 1.14, y * r * 0.5, z * r * 1.1]; },
    (x, y, z, n) => mix(fried, dark, 0.35 + n * 0.35)), std(0xffffff, 0.72, { vertexColors: true, clearcoat: 0.35, clearcoatRoughness: 0.35 }), vada);
  const sauce = (color, seed) => sculpt(80, (x, y, z) => {
    const a = Math.atan2(z, x), r = 1.24 + 0.1 * Math.sin(a * 5 + seed) + 0.06 * Math.sin(a * 9 + seed * 2), rim = Math.max(0, Math.hypot(x, z) - 0.86) / 0.14;
    return [x * r, y * 0.09 - rim * (0.1 + 0.16 * Math.max(0, Math.sin(a * 4 + seed))), z * r];
  }, () => C(color));
  const wet = { vertexColors: true, clearcoat: 1, clearcoatRoughness: 0.08 };
  const greenPool = mesh(sauce(0x2c7a12, 1), std(0xffffff, 0.3, wet), green);
  mesh(sauce(0x96200a, 2.6), std(0xffffff, 0.35, wet), red);
  const onion = std(0xf3dfe8, 0.35, { clearcoat: 0.8 }), skin = std(0xa8457a, 0.4);
  [[-0.42, 0.25, 0.5], [0.45, 0.1, 0.42], [0.02, -0.45, 0.46]].forEach(([x, z, r], i) => {
    const ring = new THREE.Group(); ring.position.set(x, 0.1 + i * 0.05, z); ring.rotation.set(0.12 * (i - 1), i, 0.1); red.add(ring);
    mesh(new THREE.TorusGeometry(r, 0.055, 12, 48), onion, ring).rotation.x = Math.PI / 2; mesh(new THREE.TorusGeometry(r + 0.045, 0.028, 10, 48), skin, ring).rotation.x = Math.PI / 2;
  });

  // The green chutney that pours from above. It is one tube, reshaped every frame.
  const RINGS = 40, SIDES = 16, pourShape = new THREE.CylinderGeometry(1, 1, 1, SIDES, RINGS, true), pourPoints = pourShape.attributes.position;
  const pour = mesh(pourShape, std(0x2c7a12, 0.25, { clearcoat: 1, clearcoatRoughness: 0.06 }), pav); pour.frustumCulled = false;
  const flow = (amount, clock) => {
    pour.visible = amount > 0.01 && amount < 0.99; if (!pour.visible) return;
    const start = amount > 0.72 ? 9 - ((amount - 0.72) / 0.27) * 9.4 : 9, end = Math.max(green.position.y + 0.05, 9 - (amount / 0.28) * (9 - green.position.y));
    for (let i = 0; i < pourPoints.count; i++) {
      const row = Math.floor(i / (SIDES + 1)); if (row > RINGS) break;
      const t = row / RINGS, y = start + (Math.min(start, end) - start) * t, a = ((i % (SIDES + 1)) / SIDES) * Math.PI * 2;
      const tip = end > green.position.y + 0.1 ? Math.min(1, (1 - t) * 7 + 0.05) ** 0.5 : 1 + Math.max(0, t - 0.93) * 11, tail = amount > 0.72 ? Math.min(1, t * 5 + 0.03) : 1;
      const r = 0.17 * tip * tail * (1 + 0.12 * Math.sin(y * 4 + clock * 9));
      pourPoints.setXYZ(i, Math.cos(a) * r + Math.sin(y * 1.5 + clock * 3) * 0.05 * (1 - t), y, Math.sin(a) * r);
    }
    pourPoints.needsUpdate = true; pourShape.computeVertexNormals();
  };

  // Crumbs that fly out as the layers part.
  const crumbs = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(0.05, 0), std(0xd08a34, 0.8), 46), one = new THREE.Object3D(); pav.add(crumbs); crumbs.frustumCulled = false;
  const seeds = Array.from({ length: 46 }, (_, i) => { const v = (k) => { const s = Math.sin(i * 91.7 + k * 47.3) * 9301.3; return s - Math.floor(s); }; return [v(1) * 6.283, v(2), v(3), v(4)]; });

  // ---------- small dishes that hop around the genie ----------
  const ring = [];
  const small = (build, size) => { const g = new THREE.Group(); build(g); scene.add(g); ring.push({ g, size }); };
  small((g) => { [base, green, vada, red, top].forEach((l) => { const c = l.clone(); c.position.y = l.userData.y; g.add(c); }); }, 0.36);
  small((g) => { // jalebi: a syrupy spiral
    const pts = []; for (let i = 0; i <= 160; i++) { const a = (i / 160) * Math.PI * 7.2, r = 0.12 + (i / 160) * 0.72; pts.push(new THREE.Vector3(Math.cos(a) * r, Math.sin(a) * r, Math.sin(a * 2.3) * 0.05)); }
    mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 260, 0.09, 12), std(0xf07c12, 0.18, { clearcoat: 1, clearcoatRoughness: 0.05 }), g);
  }, 0.62);
  small((g) => { // samosa
    const s = new THREE.TetrahedronGeometry(0.95, 14), p = s.attributes.position; // pull it back towards a pyramid with soft edges
    const tetra = [[1, 1, 1], [-1, -1, 1], [-1, 1, -1], [1, -1, -1]].map((v) => new THREE.Vector3(...v).normalize());
    for (let i = 0; i < p.count; i++) { const v = new THREE.Vector3().fromBufferAttribute(p, i).normalize(), far = Math.min(...tetra.map((t) => (v.dot(t) > -0.02 ? 1 : 0.4 / -v.dot(t)))); v.multiplyScalar((0.95 * far) * (1 + wobble(v.x * 2, v.y * 2, v.z * 2) * 0.02)); p.setXYZ(i, v.x, v.y, v.z); }
    s.computeVertexNormals(); mesh(s, std(0xd08c3c, 0.6, { clearcoat: 0.3 }), g);
  }, 0.62);
  small((g) => { // green chilli
    const curve = new THREE.CatmullRomCurve3([[-0.9, 0.25, 0], [-0.4, -0.02, 0], [0.2, -0.08, 0], [0.75, 0.12, 0], [1.02, 0.36, 0]].map((v) => new THREE.Vector3(...v)));
    const t = new THREE.TubeGeometry(curve, 60, 0.17, 16), p = t.attributes.position;
    for (let i = 0; i < p.count; i++) { const u = Math.floor(i / 17) / 60, c = curve.getPoint(u), k = Math.sin(Math.min(1, (1 - u) * 1.25) * Math.PI * 0.5) * Math.min(1, u * 9 + 0.35); p.setXYZ(i, c.x + (p.getX(i) - c.x) * k, c.y + (p.getY(i) - c.y) * k, c.z + (p.getZ(i) - c.z) * k); }
    t.computeVertexNormals(); mesh(t, std(0x3f9a2b, 0.25, { clearcoat: 1 }), g);
    const stem = mesh(new THREE.CapsuleGeometry(0.045, 0.28, 6, 10), std(0x6f8f3a, 0.6), g, -1.02, 0.33, 0); stem.rotation.z = 1.05;
  }, 0.5);
  small((g) => { mesh(new THREE.SphereGeometry(0.6, 40, 30), std(0x74300f, 0.2, { clearcoat: 1, clearcoatRoughness: 0.05 }), g); mesh(new THREE.SphereGeometry(0.62, 30, 10, 0, 6.283, 0, 0.42), std(0xf7efe0, 0.5), g).rotation.z = 0.3; }, 0.52); // gulab jamun with cream
  small((g) => { // idli
    mesh(sculpt(48, (x, y, z, n) => [x * 0.85, square(y, 1.2) * 0.34 + n * 0.012, z * 0.85], () => C(0xfbf6ea)), std(0xffffff, 0.7, { vertexColors: true }), g);
    mesh(new THREE.SphereGeometry(0.14, 20, 14), std(0x4f9a28, 0.4), g, 0.05, 0.3, 0).scale.y = 0.6;
  }, 0.6);

  return {
    // hop: 1 = dishes circle the genie, 0 = they are inside the tins. home = the genie's position.
    circle(hop, home, scale, clock, wide) {
      ring.forEach(({ g, size }, i) => {
        g.visible = hop > 0.01; if (!g.visible) return;
        const mine = Math.max(0, Math.min(1, hop * 1.6 - i * 0.1)), a = clock * 0.42 + (i / ring.length) * Math.PI * 2;
        const jump = Math.abs(Math.sin(clock * 1.9 + i * 1.3)) * 0.55, arc = Math.sin(mine * Math.PI) * 1.4;
        g.position.set(home.x + Math.cos(a) * (Math.cos(a) < 0 ? 1.6 : 2.05) * scale * wide * mine, home.y + (-0.6 + (i % 3) * 0.55 - Math.sin(a) * 1.05 + jump) * scale * mine + (1 - mine) * 0.9 * scale + arc, Math.sin(a) * 1.9 * scale * mine);
        g.rotation.set(clock * 0.9 + i, clock * 1.2 + i * 2, Math.sin(clock + i) * 0.5); g.scale.setScalar(size * scale * 0.72 * Math.min(1, mine * 1.8) + 0.0001);
      });
    },
    // show: 0 = hidden, 1 = in place. apart: 0 = closed, 1 = layers floating. pouring: 0 to 1.
    stack({ show, apart, aside, pouring, x, y, zoom, turn }, clock) {
      pav.visible = show > 0.005; if (!pav.visible) return;
      pav.position.set(x, y + (1 - show) * -7 + Math.sin(clock * 1.4) * 0.05, 0); pav.scale.setScalar(zoom);
      pav.rotation.set(0.34 - apart * 0.12, turn + (1 - show) * 3 + Math.sin(clock * 0.5) * 0.12, Math.sin(clock * 0.8) * 0.03);
      for (const l of [base, green, vada, red, top]) { l.position.y = l.userData.y + l.userData.gap * apart; l.rotation.set(Math.sin(clock + l.userData.gap) * 0.05 * apart, l.userData.gap * apart * 0.35, Math.cos(clock * 0.9 + l.userData.gap) * 0.06 * apart); }
      vada.position.x = -apart * 0.12; green.position.x = vada.position.x;
      // The top half swings aside, so the chutney can land on the vada.
      red.position.x = apart * 0.1 + aside * 1.75; top.position.x = aside * 2.05; red.rotation.z -= aside * 0.28; top.rotation.z -= aside * 0.42; red.position.y += aside * 0.35;
      pour.position.x = vada.position.x;
      const pool = Math.max(0.02, Math.min(1, (pouring - 0.24) * 2.4)); greenPool.scale.set(pool, Math.min(1, pool * 2), pool); greenPool.visible = pouring > 0.24;
      flow(pouring, clock);
      seeds.forEach(([a, r, h, s], i) => { const d = (0.9 + r * 1.5) * apart; one.position.set(Math.cos(a) * (0.7 + d), (h - 0.5) * 2.6 * apart + Math.sin(clock + i) * 0.08, Math.sin(a) * (0.6 + d * 0.7)); one.rotation.set(clock + i, i, clock * 0.7); one.scale.setScalar((0.5 + s) * Math.min(1, apart * 3) + 0.0001); one.updateMatrix(); crumbs.setMatrixAt(i, one.matrix); });
      crumbs.instanceMatrix.needsUpdate = true;
    },
  };
}
