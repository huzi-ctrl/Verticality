/* The take-apart model. Loads three.js and model.js only when the viewer comes near the screen, and draws only when something changed. */
{
  const box = document.getElementById('viewer'), $ = id => document.getElementById(id);
  const CDN = 'https://cdn.jsdelivr.net/npm/three@0.147.0/';
  const load = src => new Promise((ok, no) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = no; document.head.append(s); });

  const start = async () => {
    try {
      await load(CDN + 'build/three.min.js');
      await Promise.all([load(CDN + 'examples/js/controls/OrbitControls.js'), load('model.js')]);
      build();
    } catch (e) {
      console.error(e); box.querySelector('canvas')?.remove();
      box.querySelector('.wait').textContent = 'The 3D model needs an internet connection and a browser with WebGL. Everything it shows is in the pictures above and below.';
      $('controls').hidden = true;
    }
  };

  const bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const RAD = Math.PI / 180;

  function build() {
    const T = THREE, C = window.CAN;
    const renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.outputEncoding = T.sRGBEncoding;
    renderer.localClippingEnabled = true;
    const scene = new T.Scene(), cam = new T.PerspectiveCamera(24, 1, 10, 6000);
    cam.up.set(0, 0, 1);

    scene.add(new T.HemisphereLight(0xffffff, 0x77726a, .68));
    const lamp = (x, y, z, k) => { const l = new T.DirectionalLight(0xffffff, k); l.position.set(x, y, z); cam.add(l); cam.add(l.target); l.target.position.set(0, 0, -1); };
    lamp(-3, 4, 2.2, .66); lamp(4, 1, .8, .16);
    scene.add(cam);

    // ---- parts ----
    const root = new T.Group(); root.matrixAutoUpdate = false; scene.add(root);
    const slice = new T.Plane(new T.Vector3(0, 1, 0), -C.cut.y);              // keeps y > cut
    const geo = m => {
      const g = new T.BufferGeometry(), p = new Int16Array(bytes(m.p).buffer), n = new Int8Array(bytes(m.n).buffer), q = new Float32Array(p.length);
      for (let i = 0; i < p.length; i++) q[i] = p[i] / 100;
      g.setAttribute('position', new T.BufferAttribute(q, 3)); g.setAttribute('normal', new T.BufferAttribute(n, 3, true)); g.setIndex(new T.BufferAttribute(new Uint16Array(bytes(m.i).buffer), 1));
      return g;
    };
    const metal = new Set(['Rod', 'Parachute bar', 'Lock nut', 'Washer', 'Hatch screw', 'Hatch nut', 'Servo screw']);
    const parts = C.parts.map(d => {
      const clear = d.name === 'Vial';
      const mat = new T.MeshStandardMaterial({ color: d.colour, roughness: metal.has(d.name) ? .34 : .58, metalness: metal.has(d.name) ? .55 : 0, transparent: clear, opacity: clear ? .38 : 1, depthWrite: !clear, side: T.DoubleSide });
      mat.color.convertSRGBToLinear();
      mat.onBeforeCompile = s => { s.fragmentShader = s.fragmentShader.replace('#include <output_fragment>', '#include <output_fragment>\n  if (!gl_FrontFacing) gl_FragColor = vec4(diffuse * .92, opacity);'); };   // the inside of a cut part gets one flat colour, so it looks solid
      const m = new T.Mesh(geo(d.mesh), mat); m.matrixAutoUpdate = false; root.add(m);
      return Object.assign({}, d, { mesh: m, shut: m.geometry, wide: d.mesh2 ? geo(d.mesh2) : null });
    });

    // ---- where everything goes ----
    const at = { apart: 0, servo: 0 }, move = new T.Matrix4(), turn = new T.Matrix4(), a = new T.Matrix4(), b = new T.Matrix4();
    const S = C.servo, H = C.hinge;
    const ringTurn = arm => { const L = C.turn; for (let i = 1; i < L.length; i++) if (arm >= L[i][0]) { const [x0, y0] = L[i - 1], [x1, y1] = L[i]; return y0 + (y1 - y0) * (x0 - arm) / (x0 - x1); } return L[L.length - 1][1]; };
    const place = () => {
      const arm = S.lock + (S.stop - S.lock) * at.servo, open = Math.max(0, Math.min(1, (S.free - arm) / (S.free - S.stop))), swing = H.open * open * (2 - open);
      for (const p of parts) {
        const k = at.apart, leg = p.leg === undefined ? null : H.at[p.leg] * RAD;
        const out = (p.out || 0) * k, side = (p.across || 0) * k;
        move.makeTranslation(leg === null ? 0 : out * Math.cos(leg) - side * Math.sin(leg), leg === null ? 0 : out * Math.sin(leg) + side * Math.cos(leg), p.z * k);
        turn.identity();
        if (p.kind === 'ring') turn.makeRotationZ(-ringTurn(arm) * RAD);
        if (p.kind === 'arm') { turn.makeTranslation(S.axis[0], S.axis[1], 0); a.makeRotationZ((arm - S.lock) * RAD); turn.multiply(a); a.makeTranslation(-S.axis[0], -S.axis[1], 0); turn.multiply(a); }
        if (p.kind === 'leg' || p.kind === 'hub') { turn.makeRotationZ(leg); a.makeTranslation(H.r, 0, H.z); turn.multiply(a); a.makeRotationY(swing * RAD); turn.multiply(a); a.makeTranslation(-H.r, 0, -H.z); turn.multiply(a); a.makeRotationZ(-leg); turn.multiply(a); }
        if (p.wide) p.mesh.geometry = open > .5 ? p.wide : p.shut;
        p.mesh.matrix.multiplyMatrices(move, turn); p.mesh.matrixWorldNeedsUpdate = true;
      }
      frame();
    };

    // ---- camera ----
    const controls = new T.OrbitControls(cam, renderer.domElement);
    controls.enableZoom = false; controls.enablePan = false; controls.enableDamping = false; controls.rotateSpeed = .8;
    renderer.domElement.style.touchAction = 'pan-y';                         // up and down still scrolls the page
    let zoom = 1, picked = null, down = null;
    const heightOf = p => { const g = p.mesh.geometry; if (!g.boundingSphere) g.computeBoundingSphere(); return g.boundingSphere.center.z + p.z * at.apart; };
    const HOME = [230, -330, 150], home = () => { cam.position.set(...HOME); };
    const frame = () => {
      const lo = -30 * Math.max(at.servo, .4) - 335 * at.apart, hi = 100 + 118 * at.apart, mid = picked && zoom > 1 ? heightOf(picked[0]) : (lo + hi) / 2, long = (hi - lo) * 1.1 + 8, across = 92 + 50 * at.apart, t = Math.tan(cam.fov / 2 * RAD);
      const lie = cam.aspect > 1.15 ? Math.min(1, at.apart * 3) : 0, ease = lie * lie * (3 - 2 * lie), g = ease * Math.PI / 2, s = Math.sin(g), c = Math.cos(g);       // on a wide screen it lies down while it comes apart, top to the left
      const yaw = Math.atan2(HOME[0], -HOME[1]) * ease; a.makeRotationY(-g); b.makeTranslation(0, 0, -mid); root.matrix.makeRotationZ(yaw).multiply(a).multiply(b); root.matrixWorldNeedsUpdate = true; slice.normal.set(-Math.sin(yaw), Math.cos(yaw), 0);
      const far = Math.max((long * c + across * s) / 2 / t, (long * s + across * c) / 2 / t / cam.aspect) / zoom + 45, d = cam.position.clone().normalize();
      cam.position.copy(d).multiplyScalar(far); controls.update(); draw();
    };
    let due = false;
    const draw = () => { if (!due) { due = true; requestAnimationFrame(() => { due = false; renderer.render(scene, cam); }); } };
    controls.addEventListener('change', draw);
    const fit = () => { const w = box.clientWidth, h = box.clientHeight; renderer.setSize(w, h, false); cam.aspect = w / h; cam.updateProjectionMatrix(); frame(); };

    // ---- buttons ----
    const shellOff = () => $('shell').getAttribute('aria-pressed') === 'true', halved = () => $('half').getAttribute('aria-pressed') === 'true';
    const looks = () => {
      for (const p of parts) { p.mesh.visible = !(shellOff() && p.name === 'Shell'); p.mesh.material.clippingPlanes = halved() ? [slice] : []; p.mesh.material.needsUpdate = true; }
      draw();
    };
    const flip = id => $(id).addEventListener('click', () => { const on = $(id).getAttribute('aria-pressed') !== 'true'; $(id).setAttribute('aria-pressed', on); if (id === 'half' && on) { cam.position.set(60, -420, 70); frame(); } looks(); });
    flip('shell'); flip('half');
    $('apart').addEventListener('input', e => { at.apart = e.target.value / 100; place(); });
    $('servo').addEventListener('input', e => { at.servo = e.target.value / 100; place(); });
    $('near').addEventListener('click', () => { zoom = Math.min(4, zoom * 1.3); frame(); });
    $('far').addEventListener('click', () => { zoom = Math.max(.7, zoom / 1.3); frame(); });
    $('reset').addEventListener('click', () => { zoom = 1; at.apart = at.servo = 0; $('apart').value = $('servo').value = 0; $('shell').setAttribute('aria-pressed', false); $('half').setAttribute('aria-pressed', false); pick(null); home(); looks(); place(); });

    // ---- tap a part ----
    const ray = new T.Raycaster(), spot = new T.Vector2();
    const pick = p => {
      if (picked) picked.forEach(q => q.mesh.material.emissive.setHex(0));
      picked = p ? parts.filter(q => q.name === p.name) : null;
      if (picked) picked.forEach(q => q.mesh.material.emissive.setHex(0x3a2a12));
      const more = p && C.about[p.name]; $('named').textContent = p ? p.name + (more ? '. ' + more + '.' : '.') : '\u00a0'; frame();
    };
    renderer.domElement.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
    renderer.domElement.addEventListener('pointerup', e => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
      const r = renderer.domElement.getBoundingClientRect(); spot.set((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2); ray.setFromCamera(spot, cam);
      const hit = ray.intersectObjects(parts.filter(p => p.mesh.visible).map(p => p.mesh)).find(h => !halved() || slice.distanceToPoint(h.point) > 0);
      pick(hit ? parts.find(p => p.mesh === hit.object) : null);
    });

    renderer.domElement.setAttribute('role', 'img'); renderer.domElement.setAttribute('aria-label', '3D model of the can'); box.append(renderer.domElement);
    home(); looks(); place(); fit(); new ResizeObserver(fit).observe(box); box.querySelector('.wait').remove();
    window.VIEW = { parts, at, place, cam, controls, frame };
  }

  if (box) new IntersectionObserver((e, me) => { if (e.some(q => q.isIntersecting)) { me.disconnect(); start(); } }, { rootMargin: '500px' }).observe(box);
}
