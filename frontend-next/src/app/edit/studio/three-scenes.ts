import { customAssets } from "./assets";
import * as T from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";

type Vec = [number, number, number];
const tau = 2 * Math.PI;
const ink = 0x0e1b31,
  teal = 0x168889,
  mint = 0x67e6d8,
  amber = 0xffad46,
  red = 0xeb502f,
  ivory = 0xffeed7;
const kinds = new Set([
  ...Object.keys(customAssets),
  "rail",
  "city",
  "waterway",
  "network",
  "mechanism",
  "corridor",
  "assembly",
]);
type Animate = (t: number) => void;

type BlockEntry = { matrix: T.Matrix4; color: T.Color };

// Static scenery and repeating lights are grouped into two draw calls per moving parent.
function blocks(parent: T.Object3D) {
  const batches: BlockEntry[][] = [[], []];
  const stamp = new T.Object3D();
  function box(
    col: number,
    x: number,
    y: number,
    z: number,
    w: number,
    h: number,
    d: number,
    lit = false,
    angle = 0,
  ) {
    stamp.position.set(x, y, z);
    stamp.scale.set(w, h, d);
    stamp.rotation.set(0, angle, 0);
    stamp.updateMatrix();
    const index = batches[Number(lit)].length;
    batches[Number(lit)].push({
      matrix: stamp.matrix.clone(),
      color: new T.Color(col),
    });
    return index;
  }
  function flush() {
    const meshes: (T.InstancedMesh | undefined)[] = [undefined, undefined];
    batches.forEach((batch, i) => {
      if (!batch.length) return;
      const mesh = new T.InstancedMesh(
        new T.BoxGeometry(),
        i
          ? new T.MeshBasicMaterial()
          : new T.MeshStandardMaterial({ roughness: 0.52, metalness: 0.14 }),
        batch.length,
      );
      batch.forEach(({ matrix, color }, n) => {
        mesh.setMatrixAt(n, matrix);
        mesh.setColorAt(n, color);
      });
      mesh.computeBoundingSphere();
      parent.add(mesh);
      meshes[i] = mesh;
    });
    return { matte: meshes[0], lit: meshes[1] };
  }
  return { box, flush };
}

function solid(
  parent: T.Object3D,
  geometry: T.BufferGeometry,
  col: number,
  position: Vec,
  lit = false,
) {
  const mesh = new T.Mesh(
    geometry,
    lit
      ? new T.MeshBasicMaterial({ color: col })
      : new T.MeshStandardMaterial({
          color: col,
          metalness: 0.34,
          roughness: 0.28,
        }),
  );
  mesh.position.set(...position);
  parent.add(mesh);
  return mesh;
}

function pipe(
  parent: T.Object3D,
  points: T.Vector3[],
  radius: number,
  col: number,
  lit = false,
) {
  const curve = new T.CatmullRomCurve3(points);
  solid(parent, new T.TubeGeometry(curve, 32, radius, 6), col, [0, 0, 0], lit);
  return curve;
}

// The sky follows the view direction. The water surface is shaded in world space.
function environment(
  scene: T.Scene,
  kind: string,
  urban: boolean,
  animate: Animate[],
) {
  const studio = !urban && kind !== "corridor";
  const material = new T.ShaderMaterial({
    side: T.BackSide,
    depthWrite: false,
    uniforms: {
      urban: { value: urban },
      studio: { value: studio },
      sea: { value: kind === "waterway" },
      night: { value: kind === "rail" },
    },
    vertexShader: `varying vec3 v;void main(){v=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader: `varying vec3 v;uniform bool urban,studio,sea,night;
  void main(){
   vec3 d=normalize(v-cameraPosition);
   float glow=length(d-normalize(vec3(-.19,.082,-1.)));
   vec3 color=mix(vec3(.008,.020,.052),vec3(.032,.118,.152),smoothstep(-.8,.55,d.y));
   if(studio){
    color=mix(vec3(.012,.032,.072),vec3(.052,.172,.222),smoothstep(-.55,.28,d.y));
    color+=vec3(.048,.145,.185)*exp(-3.6*length(d.xy));
   }
   if(urban){
    color=mix(vec3(1.,.35,.12),vec3(.27,.125,.29),smoothstep(-.015,.31,d.y));
    color=mix(color,vec3(.02,.044,.13),smoothstep(.18,.59,d.y));
    if(sea)color=mix(vec3(.9,.54,.31),vec3(.016,.22,.35),smoothstep(.01,.195,d.y));
    if(night)color=mix(vec3(.59,.16,.14),vec3(.005,.02,.09),smoothstep(.015,.195,d.y));
    color+=vec3(1.,.56,.22)*exp(-14.*glow)+vec3(1.,.82,.48)*(1.-smoothstep(.045,.048,glow));
   }
   gl_FragColor=vec4(color,1.);
   #include <colorspace_fragment>
  }`,
  });
  scene.add(new T.Mesh(new T.SphereGeometry(100, 32, 20), material));
  if (!urban) return;
  const water = new T.ShaderMaterial({
    uniforms: { phase: { value: 0 } },
    vertexShader: `varying vec3 pos;void main(){vec4 p=modelMatrix*vec4(position,1.);pos=p.xyz;gl_Position=projectionMatrix*viewMatrix*p;}`,
    fragmentShader: `varying vec3 pos;uniform float phase;
  void main(){
   vec3 v=normalize(cameraPosition-pos);
   vec2 p=pos.xz;
   float w=sin(13.*p.y+1.5*sin(3.*p.x+phase)+phase)+.5*sin(21.*p.y-2.*p.x-phase);
   float shine=smoothstep(.72,1.38,w);
   vec3 c=mix(vec3(.003,.025,.066),vec3(.022,.135,.177),.47+.24*w);
   c+=shine*vec3(.16,.28,.24)*(.15+.85*exp(-.06*abs(p.y)));
   c+=vec3(.98,.34,.08)*shine*exp(-23.*abs(v.x-.19));
   gl_FragColor=vec4(mix(c,vec3(.64,.25,.18),exp(-24.*v.y)),1.);
   #include <colorspace_fragment>
  }`,
  });
  const plane = new T.Mesh(new T.PlaneGeometry(180, 180), water);
  plane.rotation.x = -Math.PI / 2;
  plane.position.y = -1.15;
  scene.add(plane);
  animate.push((t) => {
    water.uniforms.phase.value = t * 4.5;
  });
}

function skyline(scene: T.Scene, kind: string, animate: Animate[]) {
  const { box, flush } = blocks(scene);
  const shimmer = blocks(scene);
  const shimmers: {
    index: number;
    base: T.Color;
    phase: number;
    freq: number;
    min: number;
  }[] = [];
  let seed = 143;
  function random() {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  }
  const city = kind === "city";
  for (let row = 0; row < 4; row++) {
    for (let i = -18; i <= 18; i++) {
      const x = i * 1.32 + (row % 2) * 0.65,
        z = -5 - row * 2;
      const height = city
        ? 1.7 + random() * 5
        : 1 + random() * (kind === "rail" ? 4 : 2);
      const w = 0.69 + random() * 0.54;
      const y = height - 1.15;
      box(
        [0x233350, 0x384257, 0x17344a][(i * i) % 3],
        x,
        y - height / 2,
        z,
        w,
        height,
        1,
      );
      box(ink, x, y + 0.07, z, w * 0.65, 0.14, 0.6);
      if (random() > 0.68) {
        const idx = shimmer.box(
          amber,
          x,
          y + 0.16,
          z,
          0.055,
          0.065,
          0.055,
          true,
        );
        if (city) {
          shimmers.push({
            index: idx,
            base: new T.Color(amber),
            phase: random() * tau,
            freq: 2,
            min: 0.25,
          });
        }
      }
      for (let floor = 0; floor < height - 0.18; floor += 0.26) {
        for (let k = -1; k <= 1; k++) {
          if (random() > 0.5) {
            const col = random() > 0.3 ? 0xffbf67 : 0xb4e8ff;
            const winPhase = random() * tau;
            if (city && row < 2 && random() > 0.45) {
              const idx = shimmer.box(
                col,
                x + w * 0.24 * k,
                y - floor - 0.15,
                z + 0.505,
                w * 0.17,
                0.083,
                0.02,
                true,
              );
              shimmers.push({
                index: idx,
                base: new T.Color(col),
                phase: winPhase,
                freq: 1.7,
                min: 0.2,
              });
            } else {
              box(
                col,
                x + w * 0.24 * k,
                y - floor - 0.15,
                z + 0.505,
                w * 0.17,
                0.083,
                0.02,
                true,
              );
            }
          }
        }
      }
    }
  }
  if (city) {
    const elevators: {
      mesh: T.Mesh;
      x: number;
      z: number;
      h: number;
      offset: number;
    }[] = [];
    for (let n = 0; n < 3; n++) {
      const x = [-0.48, 1.08, -1.85][n],
        h = [5.8, 3.8, 2.8][n],
        z = [0, -0.6, 0.4][n];
      box(ink, x, h / 2 - 1.15, z, 1.22, h, 1.18);
      for (let floor = 0.1; floor < h; floor += 0.21) {
        const y = floor - 1.15;
        box(0x317581, x, y, z, 1.25, 0.052, 1.21);
        if (random() > 0.32) {
          const stripCol = random() > 0.45 ? mint : amber;
          const idx = shimmer.box(
            stripCol,
            x,
            y + 0.077,
            z + 0.599,
            1.1,
            0.052,
            0.016,
            true,
          );
          shimmers.push({
            index: idx,
            base: new T.Color(stripCol),
            phase: floor * 1.45 + n * 1.8,
            freq: 2,
            min: 0.32,
          });
        }
      }
      const crownIdx = shimmer.box(
        amber,
        x,
        h - 1.14,
        z,
        1.25,
        0.07,
        1.21,
        true,
      );
      shimmers.push({
        index: crownIdx,
        base: new T.Color(amber),
        phase: n * 1.2,
        freq: 2,
        min: 0.6,
      });
      box(0x255572, x, h - 0.91, z, 0.88, 0.44, 0.88);
      box(ink, x, h - 0.42, z, 0.037, 0.7, 0.037);
      const beaconIdx = shimmer.box(
        red,
        x,
        h - 0.06,
        z,
        0.09,
        0.09,
        0.09,
        true,
      );
      shimmers.push({
        index: beaconIdx,
        base: new T.Color(red),
        phase: n * 2.1,
        freq: 3,
        min: 0.2,
      });
      const lift = solid(
        scene,
        new T.BoxGeometry(0.11, 0.22, 0.05),
        n === 1 ? amber : ivory,
        [x + (n === 1 ? -0.34 : 0.34), -0.8, z + 0.61],
        true,
      );
      elevators.push({ mesh: lift, x, z, h, offset: n * 0.33 });
    }
    const { lit: shimmerMesh } = shimmer.flush();
    const workColor = new T.Color();
    animate.push((t) => {
      if (shimmerMesh?.instanceColor) {
        for (const s of shimmers) {
          const wave = 0.5 + 0.5 * Math.sin(t * tau * s.freq + s.phase);
          const gain = s.min + (1 - s.min) * wave;
          workColor.copy(s.base).multiplyScalar(gain);
          shimmerMesh.setColorAt(s.index, workColor);
        }
        shimmerMesh.instanceColor.needsUpdate = true;
      }
      for (const e of elevators) {
        const u = (t * 1.15 + e.offset) % 1;
        const travel = 0.5 - 0.5 * Math.cos(u * tau);
        e.mesh.position.y = -0.9 + travel * (e.h - 0.45);
      }
    });
  } else {
    shimmer.flush();
  }
  if (kind === "rail") {
    box(ink, 0, -0.48, 0, 56, 0.23, 1.4);
    box(amber, 0, -0.44, 0.71, 56, 0.036, 0.04, true);
    for (let n = -12; n <= 12; n++)
      box(0x34435b, n * 2, -0.87, 0, 0.32, 0.68, 1.1);
    for (const z of [-0.38, 0.38]) box(0x668293, 0, -0.326, z, 56, 0.08, 0.052);
    const signalBar = blocks(scene);
    const signals: { index: number; x: number }[] = [];
    for (let n = -10; n <= 10; n++) {
      const sx = n * 2.4;
      box(ink, sx, -0.27, 0.73, 0.05, 0.24, 0.05);
      signals.push({
        index: signalBar.box(mint, sx, -0.14, 0.73, 0.08, 0.08, 0.06, true),
        x: sx,
      });
    }
    const { lit: signalMesh } = signalBar.flush();

    const train = new T.Group();
    scene.add(train);
    const cars = blocks(train);
    for (let i = 0; i < 6; i++) {
      const x = 1.65 - 2.7 * i;
      solid(train, new RoundedBoxGeometry(2.64, 0.92, 1.06, 2, 0.14), ivory, [
        x,
        0.282,
        0,
      ]);
      cars.box(ink, x, 0.395, 0, 2.62, 0.373, 1.072);
      cars.box(red, x, 0.073, 0, 2.59, 0.114, 1.074);
      cars.box(0x2a4151, x, 0.766, 0, 1.54, 0.08, 0.7);
      for (let j = 0; j < 7; j++)
        cars.box(
          j % 3 ? 0xfbb759 : 0xffedce,
          x - 1.06 + j * 0.35,
          0.4,
          0,
          0.268,
          0.23,
          1.083,
          true,
        );
      for (const dx of [-0.85, 0.85])
        cars.box(ink, x + dx, -0.2, 0, 0.57, 0.18, 0.92);
    }
    cars.box(ink, 2.97, 0.406, 0, 0.04, 0.337, 0.88);
    for (const z of [-0.34, 0.34]) {
      cars.box(ivory, 2.97, 0.112, z, 0.05, 0.105, 0.15, true);
      cars.box(red, -13.17, 0.112, z, 0.05, 0.095, 0.13, true);
    }
    cars.flush();

    // Forward twin headlight beams with smooth longitudinal + radial falloff.
    const beamShader = (col: number, peak: number) =>
      new T.ShaderMaterial({
        transparent: true,
        depthWrite: false,
        side: T.DoubleSide,
        uniforms: {
          uColor: { value: new T.Color(col) },
          uPeak: { value: peak },
        },
        vertexShader: `varying vec2 vUv;void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
        fragmentShader: `varying vec2 vUv;uniform vec3 uColor;uniform float uPeak;
          void main(){
            float fade=pow(vUv.y,1.65);
            gl_FragColor=vec4(uColor,uPeak*fade);
          }`,
      });
    for (const [col, peak, r, len, dx] of [
      [0xffe8b6, 0.36, 0.3, 3.3, 4.6],
      [amber, 0.15, 0.56, 4.5, 5.2],
    ] as const) {
      const cone = new T.Mesh(
        new T.ConeGeometry(r, len, 20, 1, true),
        beamShader(col, peak),
      );
      cone.rotation.z = Math.PI / 2;
      cone.position.set(dx, 0.08, 0);
      train.add(cone);
    }

    const sigCol = new T.Color();
    const sigBase = new T.Color(mint);
    const sigLead = new T.Color(amber);
    animate.push((t) => {
      const tx = -4.65 + 5.6 * t;
      train.position.x = tx;
      if (signalMesh?.instanceColor) {
        const noseX = tx + 2.97;
        for (const s of signals) {
          const d = s.x - noseX;
          if (d >= -0.8 && d < 6.0) {
            sigCol.copy(sigLead).multiplyScalar(1.0 - 0.35 * (d / 6.0));
          } else {
            const pulse = 0.35 + 0.35 * Math.sin(t * tau * 2 + s.x * 0.4);
            sigCol.copy(sigBase).multiplyScalar(pulse);
          }
          signalMesh.setColorAt(s.index, sigCol);
        }
        signalMesh.instanceColor.needsUpdate = true;
      }
    });
  } else if (kind === "waterway") {
    const ship = new T.Group();
    scene.add(ship);
    const cargo = blocks(ship);
    const hull = new T.Shape();
    hull.moveTo(-2.52, -0.67);
    hull.lineTo(2.52, -0.67);
    hull.lineTo(2.02, -1.22);
    hull.lineTo(-2.4, -1.22);
    hull.closePath();
    solid(
      ship,
      new T.ExtrudeGeometry(hull, { depth: 1.3, bevelEnabled: false }),
      0x112a44,
      [0, 0, -0.65],
    );
    cargo.box(red, -0.13, -1.06, 0, 4.53, 0.127, 1.326);
    cargo.box(ivory, -1.94, -0.07, 0, 0.54, 1.2, 1);
    cargo.box(ink, -1.94, 0.4, 0, 0.67, 0.19, 1.12);
    cargo.box(ivory, -1.94, 0.52, 0, 0.75, 0.077, 1.18);
    cargo.box(ink, -1.94, 0.884, 0, 0.04, 0.72, 0.04);
    const mastBeacon = solid(
      ship,
      new T.BoxGeometry(0.09, 0.09, 0.09),
      amber,
      [-1.94, 1.26, 0],
      true,
    );
    cargo.box(mint, -1.94, 0.53, 0.61, 0.08, 0.06, 0.05, true);
    cargo.box(red, -1.94, 0.53, -0.61, 0.08, 0.06, 0.05, true);
    for (let i = 0; i < 6; i++)
      for (let k = -1; k <= 1; k++)
        for (let j = 0; j < (i % 3 ? 3 : 2); j++) {
          const x = -1.3 + i * 0.605,
            y = -0.526 + 0.298 * j,
            z = k * 0.413;
          cargo.box(
            [teal, red, amber, ivory, 0x286c9f][(i + 2 * j + k + 1) % 5],
            x,
            y,
            z,
            0.58,
            0.28,
            0.404,
          );
          for (let r = -2; r <= 2; r++)
            cargo.box(ink, x + r * 0.106, y, z + 0.204, 0.012, 0.235, 0.009);
        }
    cargo.flush();

    // Dynamic animated V-wake & stern foam trail synced deterministically with ship travel.
    const wakePairs = 22;
    const wakeCount = wakePairs * 2 + 6;
    const wakeMesh = new T.InstancedMesh(
      new T.BoxGeometry(),
      new T.MeshBasicMaterial(),
      wakeCount,
    );
    wakeMesh.frustumCulled = false;
    ship.add(wakeMesh);
    const wakeStamp = new T.Object3D();
    const wakeCol = new T.Color();
    const foamBright = new T.Color(0xdafcf8);
    const foamMid = new T.Color(0x63cfc8);
    const foamDeep = new T.Color(0x136a76);

    animate.push((t) => {
      ship.position.x = -0.88 + 1.76 * t;
      ship.position.y = 0.03 * Math.sin(t * tau * 1.5);
      ship.rotation.z = 0.015 * Math.sin(t * tau * 1.5);
      const pulse = 0.72 + 0.28 * Math.sin(t * tau * 3);
      (mastBeacon.material as T.MeshBasicMaterial).color
        .setHex(amber)
        .multiplyScalar(pulse);

      let idx = 0;
      for (const side of [-1, 1]) {
        for (let i = 0; i < wakePairs; i++) {
          const u = (i / wakePairs + t * 2.1) % 1;
          const x = 2.44 - u * 8.8;
          const z = side * (0.66 + u * 2.15);
          const len = 0.3 + 0.6 * Math.sin(u * Math.PI);
          const width = 0.05 + 0.055 * u;
          wakeStamp.position.set(x, -1.125, z);
          wakeStamp.rotation.set(0, 0.23 * side, 0);
          wakeStamp.scale.set(len, 0.016, width);
          wakeStamp.updateMatrix();
          wakeMesh.setMatrixAt(idx, wakeStamp.matrix);
          const fade = Math.max(0, 1 - u);
          wakeCol
            .copy(foamDeep)
            .lerp(foamMid, Math.min(1, fade * 1.4))
            .lerp(foamBright, fade * fade * 0.9);
          wakeMesh.setColorAt(idx, wakeCol);
          idx++;
        }
      }
      // Stern propeller wash strips right behind the hull.
      for (let i = 0; i < 6; i++) {
        const u = (i / 6 + t * 3.0) % 1;
        wakeStamp.position.set(
          -2.35 - u * 3.6,
          -1.12,
          (i % 2 ? 0.14 : -0.14) * u,
        );
        wakeStamp.rotation.set(0, 0, 0);
        wakeStamp.scale.set(0.36 + 0.35 * (1 - u), 0.015, 0.14 + 0.36 * u);
        wakeStamp.updateMatrix();
        wakeMesh.setMatrixAt(idx, wakeStamp.matrix);
        wakeCol.copy(foamDeep).lerp(foamBright, Math.pow(1 - u, 1.3));
        wakeMesh.setColorAt(idx, wakeCol);
        idx++;
      }
      wakeMesh.instanceMatrix.needsUpdate = true;
      if (wakeMesh.instanceColor) wakeMesh.instanceColor.needsUpdate = true;
    });
  }
  flush();
}

function makeGearShape(
  teeth: number,
  rootR: number,
  tipR: number,
  holes: number,
) {
  const outline = new T.Shape();
  for (let n = 0; n < teeth; n++)
    for (const [f, r] of [
      [0, rootR],
      [0.14, rootR],
      [0.32, tipR],
      [0.68, tipR],
      [0.86, rootR],
    ]) {
      const a = (tau * (n + f)) / teeth;
      if (!n && !f) outline.moveTo(r, 0);
      else outline.lineTo(r * Math.cos(a), r * Math.sin(a));
    }
  outline.closePath();
  for (let i = 0; i < holes; i++) {
    const hole = new T.Path(),
      a = (tau * i) / holes;
    const hr = holes === 6 ? rootR * 0.62 : rootR * 0.56;
    const radius = holes === 6 ? rootR * 0.22 : rootR * 0.17;
    hole.absarc(hr * Math.cos(a), hr * Math.sin(a), radius, 0, tau, true);
    outline.holes.push(hole);
  }
  return outline;
}

function gears(scene: T.Scene, animate: Animate[]) {
  // Precision dark chassis link connecting all three shafts for crisp silhouette & depth.
  const chassis = new T.Group();
  scene.add(chassis);
  const alpha = Math.atan2(0.6, 2.1);
  const beta = alpha + (5 * Math.PI) / 12;
  const g1Pos: Vec = [-1.05, -0.3, 0];
  const g2Pos: Vec = [1.05, 0.3, 0];
  const d13 = 1.075 + 0.5375 + 0.03;
  const g3Pos: Vec = [
    g1Pos[0] + d13 * Math.cos(beta),
    g1Pos[1] + d13 * Math.sin(beta),
    0,
  ];

  // Connecting precision frame rails behind the gear plane.
  const frameBar12 = solid(
    chassis,
    new RoundedBoxGeometry(2.55, 0.68, 0.14, 2, 0.06),
    0x142c44,
    [0, 0, -0.27],
  );
  frameBar12.rotation.z = alpha;
  const frameBar13 = solid(
    chassis,
    new RoundedBoxGeometry(1.95, 0.52, 0.14, 2, 0.06),
    0x142c44,
    [(g1Pos[0] + g3Pos[0]) * 0.5, (g1Pos[1] + g3Pos[1]) * 0.5, -0.27],
  );
  frameBar13.rotation.z = beta;
  for (const pos of [g1Pos, g2Pos, g3Pos]) {
    solid(chassis, new T.CylinderGeometry(0.42, 0.45, 0.18, 28), ink, [
      pos[0],
      pos[1],
      -0.24,
    ]).rotation.x = Math.PI / 2;
  }

  const omega = Math.PI * 1.35;
  const configs = [
    {
      pos: g1Pos,
      teeth: 24,
      rootR: 0.98,
      tipR: 1.155,
      holes: 6,
      col: teal,
      ringCol: mint,
      markerCol: ivory,
      phase0: alpha,
      speed: omega,
      scale: 1,
    },
    {
      pos: g2Pos,
      teeth: 24,
      rootR: 0.98,
      tipR: 1.155,
      holes: 6,
      col: amber,
      ringCol: ivory,
      markerCol: ivory,
      phase0: alpha + Math.PI - Math.PI / 24,
      speed: -omega,
      scale: 1,
    },
    {
      pos: g3Pos,
      teeth: 12,
      rootR: 0.455,
      tipR: 0.615,
      holes: 4,
      col: red,
      ringCol: amber,
      markerCol: mint,
      phase0: beta + Math.PI - Math.PI / 12,
      speed: -2 * omega,
      scale: 0.58,
    },
  ];

  for (const cfg of configs) {
    const group = new T.Group();
    group.position.set(...cfg.pos);
    scene.add(group);
    const outline = makeGearShape(cfg.teeth, cfg.rootR, cfg.tipR, cfg.holes);
    solid(
      group,
      new T.ExtrudeGeometry(outline, {
        depth: 0.32,
        bevelThickness: 0.025,
        bevelSize: 0.016,
        bevelSegments: 2,
      }),
      cfg.col,
      [0, 0, -0.16],
    );
    for (const [r, d, z, col] of [
      [0.34 * cfg.scale, 0.46, 0, ink],
      [0.23 * cfg.scale, 0.47, 0.04, ivory],
      [0.14 * cfg.scale, 0.52, 0.07, ink],
    ]) {
      solid(group, new T.CylinderGeometry(r, r, d, 32), col, [
        0,
        0,
        z,
      ]).rotation.x = Math.PI / 2;
    }
    solid(
      group,
      new T.TorusGeometry(cfg.rootR * 0.91, 0.016, 8, 64),
      cfg.ringCol,
      [0, 0, 0.187],
      true,
    );
    solid(
      group,
      new T.TorusGeometry(0.285 * cfg.scale, 0.013, 8, 48),
      mint,
      [0, 0, 0.235],
      true,
    );
    // Asymmetric phase bar & counter-pin so angular velocity reads clearly frame-to-frame.
    solid(
      group,
      new RoundedBoxGeometry(cfg.rootR * 0.54, 0.08 * cfg.scale, 0.07, 2, 0.02),
      cfg.markerCol,
      [cfg.rootR * 0.56, 0, 0.17],
      true,
    );
    solid(
      group,
      new T.CylinderGeometry(0.065 * cfg.scale, 0.065 * cfg.scale, 0.12, 16),
      cfg.markerCol,
      [-cfg.rootR * 0.62, 0, 0.16],
      true,
    ).rotation.x = Math.PI / 2;

    animate.push((t) => {
      group.rotation.z = cfg.phase0 + cfg.speed * t;
    });
  }
}

function assembly(scene: T.Scene, animate: Animate[]) {
  const root = new T.Group();
  root.rotation.z = -0.22;
  scene.add(root);
  const stack = [1.45, 1.3, 1.09, 0.89, 1.09, 1.3, 1.45];
  stack.forEach((r, i) => {
    const part = new T.Group();
    root.add(part);
    const shape = new T.Shape();
    shape.absarc(0, 0, r, 0, tau, false);
    const hole = new T.Path();
    hole.absarc(0, 0, i === 3 ? 0.17 : r * 0.63, 0, tau, true);
    shape.holes.push(hole);
    const screws = blocks(part);
    for (let j = 0; j < 12; j++) {
      const a = (tau * j) / 12;
      if (i === 3) {
        screws.box(
          ivory,
          0.595 * Math.cos(a),
          0.133,
          0.595 * Math.sin(a),
          0.38,
          0.21,
          0.057,
          false,
          -a + 0.41,
        );
      } else {
        const slot = new T.Path();
        slot.absarc(
          r * 0.82 * Math.cos(a),
          r * 0.82 * Math.sin(a),
          0.068,
          0,
          tau,
          true,
        );
        shape.holes.push(slot);
      }
    }
    // Asymmetric index lug so ring rotation is unmistakable alongside vertical separation.
    screws.box(
      i === 3 ? mint : amber,
      r * 0.94,
      0.115,
      0,
      0.14,
      0.06,
      0.09,
      true,
    );
    screws.flush();
    solid(
      part,
      new T.ExtrudeGeometry(shape, {
        depth: 0.18,
        bevelSize: 0.015,
        bevelThickness: 0.02,
        bevelSegments: 2,
      }),
      [teal, ink, amber, red, amber, ink, teal][i],
      [0, 0.09, 0],
    ).rotation.x = Math.PI / 2;
    solid(
      part,
      new T.TorusGeometry(r + 0.013, 0.019, 8, 80),
      i === 3 ? amber : mint,
      [0, 0, 0],
      true,
    ).rotation.x = Math.PI / 2;
    animate.push((t) => {
      const s = t * t * (3 - 2 * t);
      part.position.y = (i - 3) * (0.21 + 0.59 * s);
      part.rotation.y =
        i === 3 ? tau * t : (i % 2 ? 1 : -1) * 0.95 * s + i * 0.28;
    });
  });
  solid(root, new T.CylinderGeometry(0.12, 0.12, 6.0, 36), ivory, [0, 0, 0]);
  for (const endY of [-2.82, 2.82]) {
    solid(root, new T.CylinderGeometry(0.28, 0.28, 0.18, 28), ink, [
      0,
      endY,
      0,
    ]);
    solid(
      root,
      new T.TorusGeometry(0.29, 0.022, 8, 36),
      mint,
      [0, endY, 0],
      true,
    ).rotation.x = Math.PI / 2;
  }
}

function network(scene: T.Scene, animate: Animate[]) {
  const globe = new T.Group();
  scene.add(globe);
  solid(globe, new T.SphereGeometry(1.64, 48, 32), 0x0d4252, [0, 0, 0]);
  const ico = new T.IcosahedronGeometry(1.663, 6);
  const grid = new T.LineSegments(
    new T.WireframeGeometry(ico),
    new T.LineBasicMaterial({
      color: 0x4bc5c9,
      transparent: true,
      opacity: 0.5,
    }),
  );
  ico.dispose();
  globe.add(grid);

  const hub = new T.Vector3(-0.316, 0.45, 1.59);
  solid(globe, new T.SphereGeometry(0.125, 16, 12), ivory, hub.toArray(), true);

  // Concentric pulsing signal rings anchored to the primary hub normal.
  const hubNormal = hub.clone().normalize();
  const pulseRings: T.Mesh[] = [];
  for (let k = 0; k < 2; k++) {
    const ring = solid(
      globe,
      new T.TorusGeometry(0.19, 0.015, 8, 48),
      k ? amber : mint,
      hubNormal.clone().multiplyScalar(1.67).toArray(),
      true,
    );
    ring.quaternion.setFromUnitVectors(new T.Vector3(0, 0, 1), hubNormal);
    pulseRings.push(ring);
  }
  animate.push((t) => {
    pulseRings.forEach((ring, k) => {
      const u = (t * 2.1 + k * 0.5) % 1;
      const scale = 0.65 + 2.0 * u;
      ring.scale.set(scale, scale, 1);
      ring.visible = u < 0.94;
    });
  });

  // Tilted outer orbital relay rings with orbiting satellite nodes.
  for (const [tiltX, tiltZ, radius, col, speed] of [
    [1.18, 0.32, 2.14, mint, 1.15],
    [1.82, -0.45, 2.3, amber, -0.95],
  ] as const) {
    const orbitGroup = new T.Group();
    orbitGroup.rotation.set(tiltX, 0, tiltZ);
    globe.add(orbitGroup);
    solid(
      orbitGroup,
      new T.TorusGeometry(radius, 0.013, 8, 96),
      col,
      [0, 0, 0],
      true,
    );
    const sat = solid(
      orbitGroup,
      new T.SphereGeometry(0.068, 14, 10),
      ivory,
      [radius, 0, 0],
      true,
    );
    animate.push((t) => {
      const a = t * tau * speed;
      sat.position.set(radius * Math.cos(a), radius * Math.sin(a), 0);
    });
  }

  for (let i = 0; i < 10; i++) {
    const a = i * 2.4,
      target = new T.Vector3(
        Math.cos(a),
        Math.sin(a),
        0.56 + 0.55 * Math.sin(a * 7),
      ).setLength(1.69);
    const mid = hub
      .clone()
      .add(target)
      .setLength(2.42 + (i % 3) * 0.16);
    const col = i % 2 ? mint : amber;
    const curve = pipe(globe, [hub, mid, target], 0.017, col, true);
    solid(
      globe,
      new T.SphereGeometry(0.074, 16, 12),
      col,
      target.toArray(),
      true,
    );
    const lead = solid(
      globe,
      new T.SphereGeometry(0.058, 16, 12),
      ivory,
      [0, 0, 0],
      true,
    );
    const trail = solid(
      globe,
      new T.SphereGeometry(0.038, 12, 10),
      col,
      [0, 0, 0],
      true,
    );
    animate.push((t) => {
      const u = (t * 1.9 + i * 0.23) % 1;
      curve.getPoint(u, lead.position);
      curve.getPoint((u + 0.93) % 1, trail.position);
    });
  }
  animate.push((t) => {
    globe.rotation.y = -0.5 + t * 1.25;
    globe.rotation.z = 0.19;
  });
}

function corridor(scene: T.Scene, animate: Animate[]) {
  const { box, flush } = blocks(scene);
  box(ink, 0, -0.45, 0, 78, 0.68, 78);
  box(0x324051, 0, -0.065, 0, 6.5, 0.1, 78);
  for (let i = -22; i < 23; i++) {
    const z = i * 1.2,
      span = 1.44 + 1.9 * Math.min(1, Math.abs(z) / 7);
    for (const side of [-1, 1]) {
      const height = 1.23 + 1.8 * Math.sin(i * 0.87) ** 2;
      box(0x164355, (span + 2.5) * side, height / 2 - 0.1, z, 5, height, 1.17);
      box(
        0x113242,
        (span + 7.6) * side,
        (height + 1.1) / 2 - 0.1,
        z,
        5.4,
        height + 1.1,
        1.17,
      );
      box(amber, span * side, 0.14, z, 0.044, 0.065, 1.17, true);
      box(mint, side * (span - 0.08), 0.02, z, 0.032, 0.037, 0.86, true);
      box(ivory, 0, 0.001, z, 0.044, 0.018, 0.6, true);
    }
  }
  // Overhead bottleneck sensor gantries framing the pinch point.
  const beacons: T.Mesh[] = [];
  for (const gz of [-3.4, 3.4]) {
    const span = 1.44 + 1.9 * Math.min(1, Math.abs(gz) / 7);
    for (const side of [-1, 1]) {
      box(ink, side * (span - 0.06), 0.98, gz, 0.11, 1.96, 0.11);
    }
    box(ink, 0, 1.92, gz, span * 2, 0.09, 0.14);
    for (const bx of [-0.65, 0.65]) {
      beacons.push(
        solid(
          scene,
          new T.BoxGeometry(0.18, 0.07, 0.17),
          gz < 0 ? amber : mint,
          [bx, 1.98, gz],
          true,
        ),
      );
    }
  }
  flush();
  animate.push((t) => {
    beacons.forEach((b, idx) => {
      const pulse = 0.55 + 0.45 * Math.sin(t * tau * 3 + idx * 1.5);
      (b.material as T.MeshBasicMaterial).color
        .setHex(idx < 2 ? amber : mint)
        .multiplyScalar(pulse);
    });
  });

  for (const side of [-1, 1])
    for (let i = -7; i < 8; i++) {
      const truck = new T.Group();
      scene.add(truck);
      const body = blocks(truck);
      body.box(i % 2 ? teal : ivory, 0, 0.426, -0.22, 0.82, 0.642, 1.277);
      body.box(side > 0 ? red : amber, 0, 0.37, 0.734, 0.8, 0.53, 0.57);
      body.box(ink, 0, 0.512, 0.997, 0.739, 0.164, 0.055);
      for (const x of [-0.288, 0.288]) {
        body.box(ivory, x, 0.239, 1.027, 0.136, 0.057, 0.018, true);
        body.box(red, x, 0.179, -0.864, 0.136, 0.057, 0.018, true);
      }
      body.box(ink, 0, 0.085, 0, 0.74, 0.17, 1.83);
      body.flush();
      animate.push((t) => {
        const z = i * 2.85 + side * (t - 0.5) * 6.2;
        truck.position.set(
          side * (0.69 + 0.83 * Math.min(1, Math.abs(z) / 7)),
          0,
          z,
        );
        truck.rotation.y =
          (side < 0 ? Math.PI : 0) +
          side * 0.116 * Math.tanh(z * 3) * (Math.abs(z) < 7 ? 1 : 0);
      });
    }
}

function custom(scene: T.Scene, kind: string, animate: Animate[]) {
  const group = new T.Group();
  scene.add(group);
  const gold = 0xf2b454,
    steel = 0x92baca;
  const ring = (r: number, thick: number, z: number, color: number) =>
    solid(group, new T.TorusGeometry(r, thick, 12, 88), color, [0, 0, z]);
  const box = (
    parent: T.Object3D,
    x: number,
    y: number,
    z: number,
    w: number,
    h: number,
    d: number,
    color: number,
  ) => solid(parent, new T.BoxGeometry(w, h, d), color, [x, y, z]);
  if (kind === "clock") {
    group.rotation.x = -0.15;
    const dial = solid(
      group,
      new T.CylinderGeometry(1.85, 1.85, 0.38, 96),
      ivory,
      [0, 0, 0],
    );
    dial.rotation.x = Math.PI / 2;
    ring(1.86, 0.13, 0.13, ink);
    ring(1.76, 0.027, 0.21, gold);
    for (let i = 0; i < 60; i++) {
      const a = (i * tau) / 60,
        major = i % 5 === 0,
        r = major ? 1.48 : 1.57;
      box(
        group,
        r * Math.sin(a),
        r * Math.cos(a),
        0.205,
        major ? 0.09 : 0.025,
        major ? 0.31 : 0.12,
        0.03,
        ink,
      ).rotation.z = -a;
    }
    function hand(length: number, width: number, z: number, color: number) {
      const pivot = new T.Group();
      group.add(pivot);
      box(pivot, 0, length * 0.4, z, width, length * 1.2, 0.04, color);
      return pivot;
    }
    const h = hand(1, 0.14, 0.26, ink),
      m = hand(1.44, 0.09, 0.32, ink),
      s = hand(1.55, 0.043, 0.38, red);
    solid(group, new T.SphereGeometry(0.106, 24, 12), red, [0, 0, 0.4]);
    animate.push((t) => {
      const seconds = 49 + 10 * t;
      const tick = Math.floor(seconds) + Math.min(1, (seconds % 1) * 7);
      s.rotation.z = (-tick * tau) / 60;
      m.rotation.z = (-(9 + seconds / 60) * tau) / 60;
      h.rotation.z = (-(10 + 10 / 60) * tau) / 12;
    });
  } else if (kind === "satellite") {
    group.rotation.z = 0.34;
    solid(
      group,
      new RoundedBoxGeometry(1, 1.3, 0.83, 3, 0.12),
      gold,
      [0, 0, 0],
    );
    for (const side of [-1, 1]) {
      box(group, side * 1.48, 0, 0, 2.2, 0.09, 0.09, steel);
      box(group, side * 1.85, 0, 0, 2.15, 1.17, 0.09, steel);
      for (let j = 0; j < 8; j++)
        for (let k = 0; k < 4; k++)
          box(
            group,
            side * (0.925 + j * 0.265),
            (k - 1.5) * 0.28,
            0.056,
            0.246,
            0.259,
            0.03,
            (j + k) % 3 ? 0x23449a : 0x2958be,
          );
    }
    const dish = new T.Group();
    group.add(dish);
    dish.position.set(0, 0.77, 0.28);
    dish.rotation.x = 1;
    const profile = Array.from(
      { length: 18 },
      (_, i) => new T.Vector2(i * 0.047, 0.00115 * i * i),
    );
    const bowl = solid(
      dish,
      new T.LatheGeometry(profile, 56),
      ivory,
      [0, 0, 0],
    );
    bowl.material.side = T.DoubleSide;
    for (let i = 0; i < 3; i++) {
      const a = (i * tau) / 3;
      pipe(
        dish,
        [
          new T.Vector3(0.77 * Math.cos(a), 0.31, 0.77 * Math.sin(a)),
          new T.Vector3(0, 0.73, 0),
        ],
        0.017,
        steel,
      );
    }
    solid(dish, new T.SphereGeometry(0.087), red, [0, 0.73, 0]);
    const earth = solid(
      scene,
      new T.SphereGeometry(13, 96, 64),
      0x0d234b,
      [0, -16, -6],
    );
    solid(
      scene,
      new T.SphereGeometry(13.04, 96, 64),
      0x57defc,
      [0, -16, -6],
      true,
    );
    earth.position.z += 0.43;
    const stars = blocks(scene);
    for (let i = 1; i <= 520; i++)
      stars.box(
        i % 5 ? ivory : mint,
        Math.sin(i * 192.31) * 24,
        Math.cos(i * 27.38) * 19,
        -12 - (i % 9),
        0.024,
        0.024,
        0.024,
        true,
      );
    stars.flush();
    animate.push((t) => {
      group.rotation.y = -0.53 + 0.92 * t;
      group.position.y = -0.31 + 0.62 * t;
      dish.rotation.y = 0.32 * t;
    });
  } else if (kind === "chip") {
    group.rotation.x = 0.82;
    box(group, 0, 0, 0, 8, 0.19, 8, 0x10253a);
    const pins = blocks(group);

    for (let i = 0; i < 4; i++) {
      const side = new T.Group();
      group.add(side);
      side.rotation.y = (i * Math.PI) / 2;
      for (let j = -7; j <= 7; j++) {
        const x = j * 0.15;
        box(side, x, 0.13, 1.3, 0.074, 0.13, 0.51, gold);
        const path = pipe(
          side,
          [
            new T.Vector3(x, 0.105, 1.5),
            new T.Vector3(x, 0.105, 1.8),
            new T.Vector3(x * 1.94, 0.105, 2.65),
            new T.Vector3(x * 1.94, 0.105, 4),
          ],
          0.013,
          j % 3 ? teal : gold,
        );
        if (j % 3 === 0) {
          const pulse = solid(
            side,
            new T.SphereGeometry(0.046, 8, 6),
            mint,
            [0, 0, 0],
            true,
          );
          animate.push((t) =>
            pulse.position.copy(
              path.getPoint((2 * t + (j + 7) * 0.13 + i * 0.24) % 1),
            ),
          );
        }
      }
    }
    box(group, 0, 0.28, 0, 2.46, 0.31, 2.46, ink);
    box(group, 0, 0.45, 0, 2.24, 0.06, 2.24, steel);
    for (let i = -4; i <= 4; i++)
      for (let j = -4; j <= 4; j++)
        pins.box(
          (i + j) % 4 ? 0x19617e : gold,
          i * 0.217,
          0.51,
          j * 0.217,
          0.201,
          0.06,
          0.201,
        );
    pins.flush();
    box(group, 0, 0.57, 0, 0.95, 0.1, 0.95, ink);
    box(group, 0, 0.63, 0, 0.71, 0.03, 0.71, mint);
    animate.push((t) => {
      group.rotation.y = 0.45 + t * 0.66;
    });
  } else if (kind === "turbine") {
    scene.fog = new T.FogExp2(0x96b9cd, 0.032);
    scene.background = new T.Color(0x468cbb);
    const floor = solid(
      scene,
      new T.PlaneGeometry(120, 120),
      0x195746,
      [0, -2.4, 0],
    );
    floor.rotation.x = -Math.PI / 2;
    for (let i = 0; i < 13; i++) {
      const tower = new T.Group();
      scene.add(tower);
      tower.position.set(
        i === 0 ? 0 : (i % 2 ? 1 : -1) * (1.9 + (i % 4) * 1.6),
        -2.4,
        i === 0 ? 0 : -3 - i * 1.33,
      );
      solid(
        tower,
        new T.CylinderGeometry(0.063, 0.15, 3.1, 20),
        ivory,
        [0, 1.55, 0],
      );
      solid(
        tower,
        new RoundedBoxGeometry(0.34, 0.37, 0.73, 2, 0.09),
        ivory,
        [0, 3.1, 0],
      );
      const rotor = new T.Group();
      tower.add(rotor);
      rotor.position.set(0, 3.1, 0.4);
      solid(rotor, new T.SphereGeometry(0.18, 18, 12), red, [0, 0, 0]);
      for (let b = 0; b < 3; b++) {
        const blade = new T.Shape();
        blade.moveTo(-0.045, 0.1);
        blade.quadraticCurveTo(-0.2, 0.38, 0.04, 1.76);
        blade.lineTo(0.096, 1.76);
        blade.lineTo(0.073, 0.1);
        solid(
          rotor,
          new T.ExtrudeGeometry(blade, { depth: 0.038, bevelEnabled: false }),
          ivory,
          [0, 0, 0],
        ).rotation.z = (b * tau) / 3;
      }
      animate.push((t) => {
        rotor.rotation.z = i * 1.32 - t * 2.2;
      });
    }
  } else {
    group.rotation.z = -0.29;
    const endpoints = [[], []] as T.Vector3[][];
    for (let i = 0; i <= 40; i++) {
      const a = i * 0.39,
        p = new T.Vector3(Math.cos(a), i * 0.19 - 3.8, Math.sin(a));
      const q = new T.Vector3(-p.x, p.y, -p.z);
      endpoints[0].push(p);
      endpoints[1].push(q);
      if (i % 2 === 0)
        for (const [k, v] of [p, q].entries()) {
          const mid = new T.Vector3(0, v.y, 0);
          pipe(
            group,
            [mid, v],
            0.066,
            [red, gold, mint, 0x8195f2][(i / 2 + k) % 4],
          );
          solid(group, new T.SphereGeometry(0.145, 16, 12), ivory, [
            v.x,
            v.y,
            v.z,
          ]);
        }
    }
    endpoints.forEach((pts, i) =>
      solid(
        group,
        new T.TubeGeometry(new T.CatmullRomCurve3(pts), 180, 0.09, 10),
        i ? teal : gold,
        [0, 0, 0],
      ),
    );
    animate.push((t) => {
      group.rotation.y = 2.7 * t;
      group.position.y = 0.42 - t * 0.84;
    });
  }
}

const framing: Record<
  string,
  { spanW: number; spanH: number; centerY: number; pan: number }
> = {
  clock: { spanW: 5, spanH: 5, centerY: 0, pan: 0.2 },
  satellite: { spanW: 6.8, spanH: 5, centerY: 0, pan: 0.45 },
  chip: { spanW: 5.7, spanH: 5, centerY: 0.4, pan: 0.4 },
  turbine: { spanW: 5, spanH: 6, centerY: 0.2, pan: 0.22 },
  helix: { spanW: 4.45, spanH: 7.9, centerY: 0, pan: 0.34 },
  rail: { spanW: 5.9, spanH: 5.0, centerY: 0, pan: 1.62 },
  city: { spanW: 5.7, spanH: 7.4, centerY: 2.18, pan: 0.22 },
  waterway: { spanW: 6.4, spanH: 5.1, centerY: 0, pan: 1.04 },
  mechanism: { spanW: 5.5, spanH: 4.5, centerY: 0.16, pan: 0.22 },
  network: { spanW: 5.3, spanH: 5.0, centerY: 0, pan: 0.22 },
  assembly: { spanW: 4.4, spanH: 6.3, centerY: 0, pan: 0.22 },
  corridor: { spanW: 5.9, spanH: 5.1, centerY: 0, pan: 0.22 },
};

function build(kind: string) {
  const scene = new T.Scene(),
    camera = new T.PerspectiveCamera(42, 1, 0.1, 180);
  const animate: Animate[] = [];
  const urban = ["rail", "city", "waterway"].includes(kind);
  if (kind !== "turbine") environment(scene, kind, urban, animate);
  scene.fog = new T.FogExp2(
    kind === "rail"
      ? 0x5c455d
      : kind === "waterway"
        ? 0x659eb4
        : urban
          ? 0xf6a273
          : kind === "corridor"
            ? 0x0b2834
            : 0x0e2c3a,
    urban ? 0.038 : kind === "corridor" ? 0.017 : 0.014,
  );
  scene.add(new T.HemisphereLight(0xe7f4ff, 0x496383, 1.85));
  const key = new T.DirectionalLight(0xfff2d6, 2.45);
  key.position.set(4, 7, 5);
  scene.add(key);
  const rim = new T.DirectionalLight(0x8ef7ff, 2.85);
  rim.position.set(-4, 2.5, -4);
  scene.add(rim);
  if (Object.hasOwn(customAssets, kind)) custom(scene, kind, animate);
  else if (urban) skyline(scene, kind, animate);
  else if (kind === "mechanism") gears(scene, animate);
  else if (kind === "network") network(scene, animate);
  else if (kind === "assembly") assembly(scene, animate);
  else corridor(scene, animate);
  const road = kind === "corridor";
  const cfg = framing[kind] ?? framing.corridor;

  function pose(t: number, move: string, aspect: number) {
    const progress = t * t * (3 - 2 * t);
    animate.forEach((fn) => fn(t));
    const track = move === "track",
      orbit = move === "orbit";
    const scale =
      move === "wide"
        ? 1.24
        : move === "macro"
          ? 0.73
          : move === "push"
            ? 1.14 - 0.34 * progress
            : 1;
    const safeAspect = Math.max(0.2, aspect);
    const vSpan = Math.max(cfg.spanH * scale, (cfg.spanW * scale) / safeAspect);
    const distance = vSpan / (2 * Math.tan((camera.fov * Math.PI) / 360));
    const angle =
      (road ? 0.025 : kind === "network" ? 0 : urban ? 0.17 : 0.27) +
      (orbit ? progress - 0.5 : 0.105 * (t - 0.5));
    const pitch =
      (road
        ? 0.72
        : kind === "assembly"
          ? 0.35
          : kind === "city"
            ? 0.095
            : urban
              ? 0.17
              : 0.23) +
      0.045 * Math.cos(t * Math.PI);
    const x = (track ? 1.85 : cfg.pan) * (t - 0.5);
    const y =
      cfg.centerY +
      (kind === "city" && move === "macro" ? 0.05 : 0) -
      vSpan * 0.045;
    camera.position.set(
      x + Math.sin(angle) * distance * Math.cos(pitch),
      y + distance * Math.sin(pitch),
      Math.cos(angle) * distance * Math.cos(pitch),
    );
    camera.aspect = aspect;
    camera.lookAt(x, y, 0);
    camera.updateProjectionMatrix();
  }
  function dispose() {
    const geometries = new Set<T.BufferGeometry>();
    const materials = new Set<T.Material>();
    scene.traverse((node) => {
      if (
        node instanceof T.Mesh ||
        node instanceof T.Line ||
        node instanceof T.Points
      ) {
        if (node.geometry) geometries.add(node.geometry);
        const mats = Array.isArray(node.material)
          ? node.material
          : [node.material];
        for (const mat of mats) if (mat) materials.add(mat);
        if (node instanceof T.InstancedMesh) node.dispose();
      }
    });
    geometries.forEach((g) => g.dispose());
    materials.forEach((m) => m.dispose());
    scene.clear();
  }
  return { kind, scene, camera, pose, dispose };
}

let renderer: T.WebGLRenderer | undefined;
let active: ReturnType<typeof build> | undefined;
let unavailable = false;
export function disposeThree() {
  active?.dispose();
  active = undefined;
  try {
    renderer?.dispose();
    if (renderer && !renderer.getContext().isContextLost()) {
      renderer.forceContextLoss();
    }
  } catch {
    // Context may already be lost or unavailable during teardown.
  }
  renderer = undefined;
  unavailable = false;
}

// Render synchronously from normalized source time. No clocks, RAF, assets or random state.
export function drawThree(
  c: CanvasRenderingContext2D,
  kind: string,
  progress: number,
  camera: string,
): boolean {
  if (
    !kinds.has(kind) ||
    unavailable ||
    typeof document === "undefined" ||
    !Number.isFinite(progress)
  )
    return false;
  const { width, height } = c.canvas;
  if (
    !Number.isFinite(width) ||
    !Number.isFinite(height) ||
    width <= 0 ||
    height <= 0
  )
    return false;
  try {
    if (!renderer) {
      const canvas = document.createElement("canvas");
      const context = canvas.getContext("webgl2", {
        antialias: true,
        alpha: false,
      });
      if (!context) {
        unavailable = true;
        return false;
      }
      if (
        typeof context.isContextLost === "function" &&
        context.isContextLost()
      ) {
        return false;
      }
      renderer = new T.WebGLRenderer({ canvas, context, antialias: true });
    }
    if (renderer.getContext().isContextLost()) return false;
    if (active?.kind !== kind) {
      active?.dispose();
      active = build(kind);
    }
    if (
      renderer.domElement.width !== width ||
      renderer.domElement.height !== height
    )
      renderer.setSize(width, height, false);
    active.pose(Math.max(0, Math.min(1, progress)), camera, width / height);
    renderer.render(active.scene, active.camera);
    c.drawImage(renderer.domElement, 0, 0, width, height);
    return true;
  } catch {
    disposeThree();
    unavailable = true;
    return false;
  }
}
