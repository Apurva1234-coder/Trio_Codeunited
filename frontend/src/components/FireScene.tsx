"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";

type SceneProps = {
  paused: boolean;
  visible: boolean;
  complete: boolean;
  onReady: () => void;
  onUnavailable: () => void;
};

const flame = new THREE.Shape();
flame.moveTo(-0.47, -0.44);
flame.bezierCurveTo(-0.76, -0.12, -0.55, 0.30, -0.30, 0.55);
flame.bezierCurveTo(-0.34, 0.29, -0.20, 0.27, -0.13, 0.39);
flame.bezierCurveTo(0.08, 0.63, -0.02, 0.83, 0.13, 1.02);
flame.bezierCurveTo(0.13, 0.72, 0.49, 0.53, 0.48, 0.23);
flame.bezierCurveTo(0.58, 0.34, 0.59, 0.46, 0.61, 0.55);
flame.bezierCurveTo(0.84, 0.16, 0.66, -0.29, 0.37, -0.49);
flame.bezierCurveTo(0.10, -0.69, -0.29, -0.63, -0.47, -0.44);

const inner = new THREE.Shape();
inner.moveTo(-0.34, -0.37);
inner.bezierCurveTo(-0.52, -0.14, -0.31, 0.10, -0.20, 0.27);
inner.bezierCurveTo(-0.21, 0.06, -0.06, 0.11, 0.04, 0.31);
inner.bezierCurveTo(0.18, 0.16, 0.49, -0.12, 0.32, -0.37);
inner.bezierCurveTo(0.17, -0.55, -0.19, -0.55, -0.34, -0.37);

const smile = new THREE.CatmullRomCurve3([
  new THREE.Vector3(-0.13, -0.34, 0.255),
  new THREE.Vector3(0, -0.405, 0.27),
  new THREE.Vector3(0.13, -0.34, 0.255),
]);

function makeGlow() {
  const size = 64;
  const pixels = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const distance = Math.hypot((x + 0.5) / size * 2 - 1, (y + 0.5) / size * 2 - 1);
      const offset = (y * size + x) * 4;
      pixels[offset] = pixels[offset + 1] = pixels[offset + 2] = 255;
      pixels[offset + 3] = Math.round(255 * Math.max(0, 1 - distance) ** 2);
    }
  }
  const texture = new THREE.DataTexture(pixels, size, size, THREE.RGBAFormat);
  texture.needsUpdate = true;
  return texture;
}

function Limb({ side, arm, limbRef }: {
  side: number;
  arm: boolean;
  limbRef: React.RefObject<THREE.Group | null>;
}) {
  return <group ref={limbRef} position={[side * (arm ? 0.55 : 0.23), arm ? -0.16 : -0.49, arm ? 0 : -0.02]}>
    <mesh position={[side * (arm ? 0.12 : 0.015), -0.17, 0]}>
      <capsuleGeometry args={[arm ? 0.078 : 0.09, 0.27, 5, 10]} />
      <meshStandardMaterial color={arm ? "#ff983d" : "#ed6727"} roughness={0.38} />
    </mesh>
    <mesh position={[side * (arm ? 0.18 : 0.065), -0.36, 0.035]} scale={arm ? [0.11, 0.12, 0.11] : [0.17, 0.095, 0.14]}>
      <sphereGeometry args={[1, 12, 10]} />
      <meshStandardMaterial color="#ff9b47" roughness={0.35} />
    </mesh>
  </group>;
}

function Character({ paused, complete, onReady, onUnavailable }: Omit<SceneProps, "visible">) {
  const root = useRef<THREE.Group>(null);
  const flameBody = useRef<THREE.Mesh>(null);
  const eyes = useRef<THREE.Group>(null);
  const leftArm = useRef<THREE.Group>(null);
  const rightArm = useRef<THREE.Group>(null);
  const leftLeg = useRef<THREE.Group>(null);
  const rightLeg = useRef<THREE.Group>(null);
  const sparks = useRef<(THREE.Mesh | null)[]>([]);
  const ground = useRef<THREE.Mesh>(null);
  const time = useRef(0);
  const celebration = useRef(0);
  const wasComplete = useRef(false);
  const glow = useMemo(makeGlow, []);
  const { gl } = useThree();

  useEffect(() => () => glow.dispose(), [glow]);
  useEffect(() => {
    const canvas = gl.domElement;
    const lost = (event: Event) => { event.preventDefault(); onUnavailable(); };
    canvas.addEventListener("webglcontextlost", lost);
    onReady();
    return () => canvas.removeEventListener("webglcontextlost", lost);
  }, [gl, onReady, onUnavailable]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.05);
    if (!paused) time.current += dt;
    if (complete && !wasComplete.current) celebration.current = 0;
    wasComplete.current = complete;
    if (complete && !paused) celebration.current += dt;
    const t = time.current;
    const stride = t * 12;
    const jumpPhase = (t + 2) % 8;
    const jump = !complete && jumpPhase > 7.35 ? Math.sin((jumpPhase - 7.35) / 0.65 * Math.PI) * 0.30 : 0;
    const cheer = complete ? Math.max(0, 1 - celebration.current / 0.9) : 0;
    if (root.current) {
      root.current.position.y = complete ? Math.sin(cheer * Math.PI) * 0.28 : Math.abs(Math.sin(stride)) * 0.045 + jump;
      root.current.rotation.z = complete ? -0.06 * cheer : Math.sin(stride / 2) * 0.045;
      root.current.rotation.y = Math.sin(t * 1.8) * 0.09;
    }
    if (flameBody.current) {
      flameBody.current.scale.y = complete ? 1 : 1 + Math.sin(t * 7) * 0.018;
    }
    const swing = complete ? 0 : Math.sin(stride / 2) * 0.7;
    if (leftLeg.current) leftLeg.current.rotation.z = swing;
    if (rightLeg.current) rightLeg.current.rotation.z = -swing;
    if (leftArm.current) leftArm.current.rotation.z = complete ? -1.95 : -swing;
    if (rightArm.current) rightArm.current.rotation.z = complete ? 1.95 : swing;
    if (eyes.current) {
      const blink = t % 4.1;
      eyes.current.scale.y = complete ? 0.86 : blink > 3.94 ? Math.max(0.12, Math.abs(blink - 4.02) / 0.08) : 1;
    }
    if (ground.current) ground.current.scale.x = 1 - jump * 0.35;
    sparks.current.forEach((spark, i) => {
      if (!spark) return;
      const phase = (t * 0.65 + i / 9) % 1;
      if (complete) {
        spark.visible = cheer > 0;
        const angle = i * 2.4;
        spark.position.set(Math.cos(angle) * (0.5 + (1 - cheer) * 0.65), 0.25 + Math.sin(angle) * 0.7 + (1 - cheer) * 0.4, 0.22);
        spark.scale.setScalar(0.045 * cheer);
      } else {
        spark.visible = true;
        spark.position.set(-0.42 - phase * 1.05, -0.38 + phase * 0.52 + Math.sin(i * 2.1) * 0.18, Math.cos(i * 1.7) * 0.20);
        spark.scale.setScalar(0.045 * Math.sin(phase * Math.PI));
      }
    });
  });

  return <>
    <ambientLight intensity={1.4} color="#ffcfad" />
    <directionalLight position={[2, 3, 4]} intensity={2.6} color="#ffe0b6" />
    <pointLight position={[-2, 1, -1]} intensity={15} color="#ff5b18" />
    <pointLight position={[2, -1, 2]} intensity={5} color="#ff8b36" />
    <mesh ref={ground} position={[0, -1.05, -0.10]} rotation={[-Math.PI / 2, 0, 0]} scale={[1.22, 0.49, 1]}>
      <planeGeometry args={[2, 2]} />
      <meshBasicMaterial map={glow} color="#ff8736" transparent opacity={0.75} depthWrite={false} blending={THREE.AdditiveBlending} />
    </mesh>
    <sprite position={[0, 0.0, -0.35]} scale={[2.6, 2.9, 1]}>
      <spriteMaterial map={glow} color="#ff5819" transparent opacity={0.48} blending={THREE.AdditiveBlending} depthWrite={false} />
    </sprite>
    <group ref={root}>
      <Limb side={-1} arm={false} limbRef={leftLeg} />
      <Limb side={1} arm={false} limbRef={rightLeg} />
      <Limb side={-1} arm limbRef={leftArm} />
      <Limb side={1} arm limbRef={rightArm} />
      <mesh ref={flameBody} position={[0, 0, -0.20]}>
        <extrudeGeometry args={[flame, { depth: 0.30, bevelEnabled: true, bevelThickness: 0.10, bevelSize: 0.075, bevelSegments: 5, curveSegments: 18, steps: 1 }]} />
        <meshPhysicalMaterial color="#ff7827" emissive="#ec3d0b" emissiveIntensity={0.22} roughness={0.27} metalness={0.08} clearcoat={0.75} clearcoatRoughness={0.22} />
      </mesh>
      <mesh position={[0, 0, 0.195]}>
        <extrudeGeometry args={[inner, { depth: 0.015, bevelEnabled: true, bevelThickness: 0.025, bevelSize: 0.025, bevelSegments: 3, curveSegments: 14 }]} />
        <meshStandardMaterial color="#ffb65a" emissive="#ff791e" emissiveIntensity={0.18} roughness={0.36} />
      </mesh>
      <group ref={eyes} position={[0, -0.10, 0.25]}>
        {[-0.19, 0.17].map(x => <group key={x} position={[x, 0, 0]}>
          <mesh scale={[0.115, 0.155, 0.075]}>
            <sphereGeometry args={[1, 16, 12]} />
            <meshPhysicalMaterial color="#35201c" roughness={0.16} clearcoat={1} />
          </mesh>
          <mesh position={[-0.026, 0.052, 0.062]} scale={[0.032, 0.034, 0.015]}>
            <sphereGeometry args={[1, 10, 8]} />
            <meshBasicMaterial color="#fff0cf" />
          </mesh>
        </group>)}
      </group>
      {complete ? <mesh position={[0, -0.36, 0.267]} scale={[0.12, 0.068, 0.025]}>
        <sphereGeometry args={[1, 16, 10]} />
        <meshStandardMaterial color="#84341b" roughness={0.5} />
      </mesh> : <mesh>
        <tubeGeometry args={[smile, 16, 0.023, 8, false]} />
        <meshStandardMaterial color="#84341b" roughness={0.5} />
      </mesh>}
    </group>
    {Array.from({ length: 9 }, (_, i) => <mesh key={i} ref={node => { sparks.current[i] = node; }}>
      <sphereGeometry args={[1, 8, 6]} />
      <meshBasicMaterial color={i % 2 ? "#ff7932" : "#ffd28a"} />
    </mesh>)}
  </>;
}

export default function FireScene(props: SceneProps) {
  return <Canvas
    aria-hidden="true"
    camera={{ position: [0, 0.10, 5.1], fov: 36 }}
    dpr={[1, 1.25]}
    frameloop={props.visible && !props.paused ? "always" : "demand"}
    gl={{ alpha: true, antialias: true, powerPreference: "low-power" }}
    onCreated={({ gl }) => gl.setClearColor(0x000000, 0)}
  >
    <Character paused={props.paused} complete={props.complete} onReady={props.onReady} onUnavailable={props.onUnavailable} />
  </Canvas>;
}
