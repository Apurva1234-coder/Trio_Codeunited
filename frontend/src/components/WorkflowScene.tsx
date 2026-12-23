"use client";

import { Canvas, useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type RefObject } from "react";
import * as THREE from "three";
import styles from "./WorkflowPreview.module.css";

type Stage = {
  label: string;
  title: string;
  icon: "notes" | "check" | "brief";
  width: number;
};

const stages: Stage[] = [
  { label: "INPUT", title: "Client Notes", icon: "notes", width: 2.95 },
  { label: "VERIFIED", title: "Evidence", icon: "check", width: 3.3 },
  { label: "OUTPUT", title: "Brief", icon: "brief", width: 2.8 },
];
const height = 1.32;
const depth = .55;
const bevel = .085;
const orbitCenter = new THREE.Vector3(0, .05, -.3);

function orbitalPosition(angle: number, target: THREE.Vector3) {
  return target.set(
    3.25 * Math.cos(angle),
    .05 + 1.5 * Math.sin(angle) + .2 * Math.cos(angle),
    -.3 + 1.65 * Math.sin(angle) - .35 * Math.cos(angle)
  );
}

function roundedShape(width: number, h: number, radius: number) {
  const x = -width / 2, y = -h / 2;
  const s = new THREE.Shape();
  s.moveTo(x + radius, y);
  s.lineTo(x + width - radius, y);
  s.quadraticCurveTo(x + width, y, x + width, y + radius);
  s.lineTo(x + width, y + h - radius);
  s.quadraticCurveTo(x + width, y + h, x + width - radius, y + h);
  s.lineTo(x + radius, y + h);
  s.quadraticCurveTo(x, y + h, x, y + h - radius);
  s.lineTo(x, y + radius);
  s.quadraticCurveTo(x, y, x + radius, y);
  return s;
}

function outline(shape: THREE.Shape, z: number) {
  const points = shape.getPoints(10);
  const path = new THREE.CurvePath<THREE.Vector3>();
  for (let i = 1; i < points.length; i++) {
    path.add(new THREE.LineCurve3(
      new THREE.Vector3(points[i - 1].x, points[i - 1].y, z),
      new THREE.Vector3(points[i].x, points[i].y, z)
    ));
  }
  return new THREE.TubeGeometry(path, 128, .014, 6, true);
}

function labelTexture(stage: Stage) {
  const canvas = document.createElement("canvas");
  canvas.width = 768;
  canvas.height = 288;
  const ctx = canvas.getContext("2d")!;
  ctx.fillStyle = stage.icon === "check" ? "#ad3e22" : "#55291e";
  ctx.strokeStyle = "#ff8855";
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.roundRect(35, 77, 120, 120, 25);
  ctx.fill();
  ctx.stroke();
  ctx.save();
  ctx.translate(56, 96);
  ctx.strokeStyle = "#ffd3aa";
  ctx.lineWidth = 5;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.beginPath();
  if (stage.icon === "check") {
    ctx.moveTo(3, 42); ctx.lineTo(25, 63); ctx.lineTo(74, 12);
  } else {
    ctx.moveTo(9, 3); ctx.lineTo(53, 3); ctx.lineTo(72, 22);
    ctx.lineTo(72, 78); ctx.lineTo(9, 78); ctx.closePath();
    ctx.moveTo(52, 4); ctx.lineTo(52, 23); ctx.lineTo(71, 23);
    ctx.moveTo(22, 39); ctx.lineTo(57, 39);
    ctx.moveTo(22, 55); ctx.lineTo(57, 55);
  }
  ctx.stroke();
  ctx.restore();
  ctx.textBaseline = "middle";
  ctx.fillStyle = "#ff9b73";
  ctx.font = "700 37px system-ui, sans-serif";
  ctx.fillText(stage.label, 182, 91);
  ctx.fillStyle = "#fff0d9";
  ctx.font = "700 68px system-ui, sans-serif";
  ctx.fillText(stage.title, 182, 164);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 4;
  return texture;
}

function glowTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const ctx = canvas.getContext("2d")!;
  const gradient = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  gradient.addColorStop(0, "rgba(255,235,185,1)");
  gradient.addColorStop(.18, "rgba(255,137,62,.85)");
  gradient.addColorStop(.48, "rgba(255,68,20,.25)");
  gradient.addColorStop(1, "rgba(255,55,10,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 64, 64);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function shadowTexture() {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 64;
  const ctx = canvas.getContext("2d")!;
  const gradient = ctx.createRadialGradient(32, 32, 8, 32, 32, 32);
  gradient.addColorStop(0, "rgba(0,0,0,.65)");
  gradient.addColorStop(.65, "rgba(0,0,0,.24)");
  gradient.addColorStop(1, "rgba(0,0,0,0)");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(canvas);
}

function Card({ stage, index, group, hovered, reduced, edge }: {
  stage: Stage;
  index: number;
  group: RefObject<THREE.Group | null>;
  hovered: RefObject<number>;
  reduced: boolean;
  edge: RefObject<THREE.MeshStandardMaterial | null>;
}) {
  const resources = useMemo(() => {
    const shape = roundedShape(stage.width, height, .17);
    const body = new THREE.ExtrudeGeometry(shape, {
      depth, bevelEnabled: true, bevelThickness: bevel, bevelSize: bevel,
      bevelSegments: 5, curveSegments: 14, steps: 1,
    });
    body.translate(0, 0, -depth / 2);
    const rim = outline(shape, depth / 2 + bevel + .003);
    const backRim = outline(shape, -depth / 2 - bevel);
    const inset = new THREE.ShapeGeometry(roundedShape(stage.width - .075, height - .075, .15), 16);
    return { body, rim, backRim, inset, label: labelTexture(stage), shadow: shadowTexture() };
  }, [stage]);
  useEffect(() => () => {
    resources.body.dispose();
    resources.rim.dispose();
    resources.backRim.dispose();
    resources.inset.dispose();
    resources.label.dispose();
    resources.shadow.dispose();
  }, [resources]);
  function enter(event: ThreeEvent<PointerEvent>) {
    event.stopPropagation();
    if (!reduced) hovered.current = index;
  }
  return (
    <group ref={group}
      onPointerOver={enter} onPointerMove={enter}
      onPointerOut={() => { if (hovered.current === index) hovered.current = -1; }}>
      <mesh position={[0, -.08, -depth / 2 - bevel - .08]} raycast={() => {}}>
        <planeGeometry args={[stage.width * 1.28, height * 1.7]} />
        <meshBasicMaterial map={resources.shadow} transparent depthWrite={false} />
      </mesh>
      <mesh geometry={resources.body} renderOrder={1}>
        <meshPhysicalMaterial attach="material-0" color={index === 1 ? "#573326" : "#382821"}
          metalness={.32} roughness={.19} clearcoat={1} clearcoatRoughness={.09}
          transparent opacity={.86} envMapIntensity={1.6} />
        <meshPhysicalMaterial attach="material-1" color="#713b29" metalness={.65}
          roughness={.23} clearcoat={1} clearcoatRoughness={.12} envMapIntensity={1.8} />
      </mesh>
      <mesh geometry={resources.backRim}>
        <meshStandardMaterial color="#a74827" emissive="#b53512" emissiveIntensity={.24} metalness={.6} roughness={.3} />
      </mesh>
      <mesh geometry={resources.inset} position={[0, 0, depth / 2 + bevel + .003]} renderOrder={2}>
        <meshPhysicalMaterial color="#4b352c" transparent opacity={.18} depthWrite={false}
          metalness={.4} roughness={.12} clearcoat={1} envMapIntensity={2} />
      </mesh>
      <mesh geometry={resources.rim}>
        <meshStandardMaterial ref={edge} color={index === 1 ? "#ff8050" : "#b95835"}
          emissive="#f34a1b" emissiveIntensity={index === 1 ? .65 : .24} metalness={.55} roughness={.3} />
      </mesh>
      <mesh position={[0, 0, depth / 2 + bevel + .012]} renderOrder={3}>
        <planeGeometry args={[stage.width - .06, height - .04]} />
        <meshBasicMaterial map={resources.label} transparent toneMapped={false} depthWrite={false} />
      </mesh>
    </group>
  );
}

function Orbit({ index, glow, reduced }: { index: number; glow: THREE.Texture; reduced: boolean }) {
  const group = useRef<THREE.Group>(null);
  const particle = useRef<THREE.Group>(null);
  const secondParticle = useRef<THREE.Group>(null);
  const scale = [1.16, .83][index];
  useFrame(({ clock }) => {
    const t = reduced ? 0 : clock.elapsedTime;
    if (group.current) {
      group.current.rotation.set(Math.sin(t * .12 + index) * .045,
        Math.sin(t * .1 + index) * .05, Math.sin(t * .09 + index) * .035);
    }
    if (particle.current) {
      orbitalPosition(t * (.48 + index * .09) + index * 2, particle.current.position)
        .sub(orbitCenter).multiplyScalar(scale);
    }
    if (secondParticle.current) {
      orbitalPosition(t * (.48 + index * .09) + index * 2 + Math.PI, secondParticle.current.position)
        .sub(orbitCenter).multiplyScalar(scale);
    }
  });
  const geometry = useMemo(() => {
    const points = Array.from({ length: 128 }, (_, i) => {
      const a = i / 128 * Math.PI * 2;
      return orbitalPosition(a, new THREE.Vector3()).sub(orbitCenter).multiplyScalar(scale);
    });
    return new THREE.TubeGeometry(new THREE.CatmullRomCurve3(points, true), 128, .012, 6, true);
  }, [scale]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return (
    <group ref={group} position={orbitCenter}>
      <mesh geometry={geometry}>
        <meshStandardMaterial color="#dc6534" emissive="#d54216" emissiveIntensity={.65}
          metalness={.55} roughness={.28} />
      </mesh>
      <group ref={particle}>
        <mesh><sphereGeometry args={[.028, 10, 8]} /><meshBasicMaterial color={index === 1 ? "#ff654a" : "#ffc48e"} toneMapped={false} /></mesh>
        <sprite scale={[.27, .27, 1]}><spriteMaterial map={glow} color={index === 1 ? "#ff6b48" : "#ffffff"} transparent blending={THREE.AdditiveBlending} depthWrite={false} /></sprite>
      </group>
      <group ref={secondParticle}>
        <mesh><sphereGeometry args={[.021, 10, 8]} /><meshBasicMaterial color="#ff9b57" toneMapped={false} /></mesh>
        <sprite scale={[.19, .19, 1]}><spriteMaterial map={glow} transparent blending={THREE.AdditiveBlending} depthWrite={false} /></sprite>
      </group>
    </group>
  );
}

type Connection = {
  curve: THREE.CubicBezierCurve3;
  geometry: THREE.TubeGeometry;
};

function makeConnection(): Connection {
  const curve = new THREE.CubicBezierCurve3(
    new THREE.Vector3(-1, 0, 0), new THREE.Vector3(-.3, 0, .2),
    new THREE.Vector3(.3, 0, .2), new THREE.Vector3(1, 0, 0)
  );
  const geometry = new THREE.TubeGeometry(curve, 32, .018, 6, false);
  return { curve, geometry };
}

function anchorToward(card: THREE.Group, other: THREE.Group, width: number, target: THREE.Vector3) {
  target.copy(other.position);
  card.worldToLocal(target);
  const extent = Math.max(Math.abs(target.x) / (width / 2), Math.abs(target.y) / (height / 2), .001);
  target.set(target.x / extent, target.y / extent, 0);
  return card.localToWorld(target);
}

function updateTube(connection: Connection, scratch: {
  point: THREE.Vector3; tangent: THREE.Vector3; normal: THREE.Vector3;
  binormal: THREE.Vector3; radial: THREE.Vector3; axis: THREE.Vector3;
}) {
  const position = connection.geometry.attributes.position;
  const normals = connection.geometry.attributes.normal;
  const { v0, v1, v2, v3 } = connection.curve;
  for (let i = 0; i <= 32; i++) {
    const t = i / 32;
    const u = 1 - t;
    connection.curve.getPoint(t, scratch.point);
    scratch.tangent.set(
      u * u * (v1.x - v0.x) + 2 * u * t * (v2.x - v1.x) + t * t * (v3.x - v2.x),
      u * u * (v1.y - v0.y) + 2 * u * t * (v2.y - v1.y) + t * t * (v3.y - v2.y),
      u * u * (v1.z - v0.z) + 2 * u * t * (v2.z - v1.z) + t * t * (v3.z - v2.z)
    ).normalize();
    scratch.normal.crossVectors(scratch.tangent, scratch.axis).normalize();
    scratch.binormal.crossVectors(scratch.normal, scratch.tangent).normalize();
    for (let j = 0; j <= 6; j++) {
      const angle = j / 6 * Math.PI * 2;
      scratch.radial.copy(scratch.normal).multiplyScalar(Math.cos(angle))
        .addScaledVector(scratch.binormal, Math.sin(angle));
      const index = i * 7 + j;
      normals.setXYZ(index, scratch.radial.x, scratch.radial.y, scratch.radial.z);
      position.setXYZ(index, scratch.point.x + scratch.radial.x * .018,
        scratch.point.y + scratch.radial.y * .018, scratch.point.z + scratch.radial.z * .018);
    }
  }
  position.needsUpdate = true;
  normals.needsUpdate = true;
}

function SceneContents({ pointer, reduced, onUnavailable }: {
  pointer: RefObject<{ x: number; y: number }>;
  reduced: boolean;
  onUnavailable: () => void;
}) {
  const { camera, gl, scene, events } = useThree();
  const rimLight = useRef<THREE.PointLight>(null);
  const fillLight = useRef<THREE.PointLight>(null);
  const card0 = useRef<THREE.Group>(null), card1 = useRef<THREE.Group>(null), card2 = useRef<THREE.Group>(null);
  const edge0 = useRef<THREE.MeshStandardMaterial>(null), edge1 = useRef<THREE.MeshStandardMaterial>(null), edge2 = useRef<THREE.MeshStandardMaterial>(null);
  const edges = [edge0, edge1, edge2];
  const cardRefs = [card0, card1, card2];
  const hovered = useRef(-1);
  const orbit = useRef({ angle: Math.PI + .15, speed: 1 });
  const pulse0 = useRef<THREE.Group>(null), pulse1 = useRef<THREE.Group>(null);
  const pulses = [pulse0, pulse1];
  const glow = useMemo(glowTexture, []);
  const connections = useMemo(() => [makeConnection(), makeConnection()], []);
  const scratch = useMemo(() => ({
    a: new THREE.Vector3(), b: new THREE.Vector3(),
    point: new THREE.Vector3(), target: new THREE.Vector3(),
    tangent: new THREE.Vector3(), normal: new THREE.Vector3(), binormal: new THREE.Vector3(),
    radial: new THREE.Vector3(), axis: new THREE.Vector3(0, 0, 1),
    tilt: new THREE.Euler(), orientation: new THREE.Quaternion(), rotation: new THREE.Quaternion(),
  }), []);
  useEffect(() => {
    const canvas = gl.domElement;
    const lost = (event: Event) => { event.preventDefault(); onUnavailable(); };
    canvas.addEventListener("webglcontextlost", lost);
    return () => canvas.removeEventListener("webglcontextlost", lost);
  }, [gl, onUnavailable]);
  useEffect(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 512; canvas.height = 256;
    const ctx = canvas.getContext("2d")!;
    const gradient = ctx.createLinearGradient(0, 0, 0, 256);
    gradient.addColorStop(0, "#c6a48c"); gradient.addColorStop(.4, "#49342d"); gradient.addColorStop(1, "#130f0e");
    ctx.fillStyle = gradient; ctx.fillRect(0, 0, 512, 256);
    // Broad studio strips create reflections across the bevels and glass.
    ctx.fillStyle = "#ffe2bb"; ctx.fillRect(38, 32, 130, 13);
    ctx.fillStyle = "#ff8a53"; ctx.fillRect(306, 59, 90, 21);
    ctx.fillStyle = "#a95434"; ctx.fillRect(216, 97, 18, 48);
    const environment = new THREE.CanvasTexture(canvas);
    environment.mapping = THREE.EquirectangularReflectionMapping;
    environment.colorSpace = THREE.SRGBColorSpace;
    scene.environment = environment;
    scene.environmentIntensity = .75;
    return () => { scene.environment = null; environment.dispose(); };
  }, [scene]);
  useEffect(() => () => {
    glow.dispose();
    connections.forEach(connection => connection.geometry.dispose());
  }, [glow, connections]);

  useFrame(({ clock }, delta) => {
    const t = reduced ? 0 : clock.elapsedTime;
    const dt = Math.min(delta, .1);
    const blend = 1 - Math.exp(-dt * 5);
    const motion = orbit.current;
    motion.speed = THREE.MathUtils.lerp(motion.speed, hovered.current >= 0 ? .22 : 1, blend);
    if (!reduced) motion.angle += dt * (Math.PI * 2 / 14) * motion.speed;
    if (rimLight.current) {
      rimLight.current.position.set(3.8 * Math.cos(motion.angle * .7), 1.7 * Math.sin(motion.angle * .7), 2.5);
    }
    if (fillLight.current) {
      fillLight.current.position.set(-3 * Math.cos(motion.angle * .6), -1.5, -2.5);
    }
    scene.environmentRotation.y = motion.angle * .22;
    scratch.target.set(.28 + (reduced ? 0 : pointer.current.x * .8), .75 + (reduced ? 0 : pointer.current.y * .5), 10.7);
    camera.position.lerp(scratch.target, reduced ? 1 : blend);
    camera.lookAt(0, .05, 0);
    const phase = (t % 5.4) / 5.4;
    cardRefs.forEach((ref, i) => {
      const card = ref.current;
      if (!card) return;
      const stage = stages[i], active = !reduced && hovered.current === i;
      const angle = motion.angle + i * Math.PI * 2 / 3;
      orbitalPosition(angle, card.position);
      scratch.tilt.set(-.27 + Math.sin(angle) * .055 + (active ? -.04 : 0),
        Math.cos(angle) * .38 + (active ? .05 : 0), Math.sin(angle) * .045);
      scratch.orientation.copy(camera.quaternion).multiply(scratch.rotation.setFromEuler(scratch.tilt));
      card.quaternion.slerp(scratch.orientation, reduced ? 1 : blend);
      card.updateMatrixWorld();
      const arrival = i === 1 ? Math.max(0, 1 - Math.abs(phase - .43) * 17)
        : i === 2 ? Math.max(0, 1 - Math.abs(phase - .88) * 17) : 0;
      if (edges[i].current) edges[i].current!.emissiveIntensity = (i === 1 ? .65 : .24) + (active ? .9 : 0) + arrival * 1.8;
    });
    if (hovered.current >= 0 && !reduced) events.update?.();
    connections.forEach((connection, i) => {
      const from = cardRefs[i].current, to = cardRefs[i + 1].current;
      if (!from || !to) return;
      anchorToward(from, to, stages[i].width, scratch.a);
      anchorToward(to, from, stages[i + 1].width, scratch.b);
      connection.curve.v0.copy(scratch.a);
      connection.curve.v1.copy(scratch.a).lerp(scratch.b, 1 / 3);
      connection.curve.v2.copy(scratch.a).lerp(scratch.b, 2 / 3);
      connection.curve.v1.z += .32;
      connection.curve.v2.z += .32;
      connection.curve.v1.y += .12;
      connection.curve.v2.y += .12;
      connection.curve.v3.copy(scratch.b);
      updateTube(connection, scratch);
      const pulse = pulses[i].current;
      if (pulse) {
        const progress = i === 0 ? (phase - .06) / .37 : (phase - .49) / .39;
        pulse.visible = !reduced && progress >= 0 && progress <= 1;
        connection.curve.getPoint(THREE.MathUtils.clamp(progress, 0, 1), scratch.point);
        pulse.position.copy(scratch.point);
      }
    });
  });

  return (
    <>
      <ambientLight intensity={.65} color="#ffe4cf" />
      <directionalLight position={[2, 5, 6]} intensity={2.2} color="#ffe1bd" />
      <directionalLight position={[-3, 1, -4]} intensity={2} color="#ff4220" />
      <pointLight ref={rimLight} position={[-3, 1, 3]} intensity={20} distance={10} color="#ff8747" />
      <pointLight ref={fillLight} position={[3, -2, 1]} intensity={12} distance={8} color="#e82d18" />
      <sprite position={orbitCenter} scale={[1.7, 1.7, 1]}>
        <spriteMaterial map={glow} transparent opacity={.24} blending={THREE.AdditiveBlending} depthWrite={false} />
      </sprite>
      {[
        [-2.2, .9, -2.8, .72], [1.9, -.8, -3.1, .9], [.3, 1.5, -2.5, .55],
      ].map(([x, y, z, size], i) => (
        <sprite key={i} position={[x, y, z]} scale={[size, size, 1]}>
          <spriteMaterial map={glow} transparent opacity={.12} blending={THREE.AdditiveBlending} depthWrite={false} />
        </sprite>
      ))}
      {[0, 1].map(i => <Orbit key={i} index={i} glow={glow} reduced={reduced} />)}
      {stages.map((stage, i) => <Card key={stage.icon} stage={stage} index={i} group={cardRefs[i]}
        hovered={hovered} reduced={reduced} edge={edges[i]} />)}
      {connections.map((connection, i) => (
        <group key={i}>
          <mesh geometry={connection.geometry} frustumCulled={false}>
            <meshStandardMaterial color="#bd613c" emissive="#a23816" emissiveIntensity={.55} metalness={.5} roughness={.3} />
          </mesh>
          <group ref={pulses[i]}>
            <mesh><sphereGeometry args={[.055, 12, 8]} /><meshBasicMaterial color="#ffe0a8" toneMapped={false} /></mesh>
            <sprite scale={[.43, .43, 1]}><spriteMaterial map={glow} transparent blending={THREE.AdditiveBlending} depthWrite={false} /></sprite>
          </group>
        </group>
      ))}
    </>
  );
}

export default function WorkflowScene({ pointer, visible, reduced, onUnavailable }: {
  pointer: RefObject<{ x: number; y: number }>;
  visible: boolean;
  reduced: boolean;
  onUnavailable: () => void;
}) {
  return (
    <div className={styles.canvas}>
      <Canvas camera={{ position: [.28, .75, 10.7], fov: 30, near: .1, far: 50 }}
        dpr={[1, 1.5]} frameloop={visible ? (reduced ? "demand" : "always") : "never"}
        gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}
        onCreated={({ gl }) => { gl.setClearColor(0x000000, 0); }}>
        <SceneContents pointer={pointer} reduced={reduced} onUnavailable={onUnavailable} />
      </Canvas>
    </div>
  );
}
