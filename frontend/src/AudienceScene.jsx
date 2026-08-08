import React, { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { Environment, Html } from '@react-three/drei'
import * as THREE from 'three'

// The laptop display, in world units. The screenshot is painted onto the
// display as a real WebGL texture (not DOM), so it lives in the 3D depth
// buffer and scales with the laptop when the tester walks to the stage.
const SCREEN_W = .68
const SCREEN_H = .36

// The capture is fetched as a blob (the API host is cross-origin, and fetch is
// already how every other call reaches it) and drawn into a canvas cropped to
// the display aspect from the top, so the page header is never squashed.
function useScreenshotTexture(url) {
  const [texture, setTexture] = useState(null)
  useEffect(() => {
    if (!url) { setTexture(null); return }
    let cancelled = false
    let made = null
    ;(async () => {
      try {
        const response = await fetch(url)
        if (!response.ok) throw new Error(`${response.status} ${response.statusText}`)
        const bitmap = await createImageBitmap(await response.blob())
        if (cancelled) { bitmap.close?.(); return }
        const width = Math.min(bitmap.width, 2048)
        const height = Math.round(width * (SCREEN_H / SCREEN_W))
        const canvas = document.createElement('canvas')
        canvas.width = width
        canvas.height = height
        const context = canvas.getContext('2d')
        context.fillStyle = '#0b0b0e'
        context.fillRect(0, 0, width, height)
        // Cover-crop from the top edge: full page width, cut off at the fold.
        const drawHeight = Math.round(width * (bitmap.height / bitmap.width))
        context.drawImage(bitmap, 0, 0, width, drawHeight)
        bitmap.close?.()
        made = new THREE.CanvasTexture(canvas)
        made.colorSpace = THREE.SRGBColorSpace
        made.anisotropy = 8
        setTexture(made)
      } catch (error) {
        console.error('[chorus] screenshot texture failed', url, error)
        if (!cancelled) setTexture(null)
      }
    })()
    return () => {
      cancelled = true
      made?.dispose()
    }
  }, [url])
  return texture
}

const SKINS = ['#d6aa82','#b97954','#8e5c42','#e0b895','#a96e4e','#c58b65']
const SHIRTS = ['#343a46','#4b3e4c','#334745','#4b4a38','#3b4054','#563f42','#41464d']

function Chair({ person, visible = true }) {
  return (
    <group position={person.position} scale={person.scale} visible={visible}>
      <mesh position={[0,.58,-.08]} castShadow receiveShadow>
        <boxGeometry args={[.74,.12,.66]} />
        <meshStandardMaterial color="#292b31" roughness={.72} />
      </mesh>
      <mesh position={[0,.94,-.39]} rotation={[.08,0,0]} castShadow>
        <boxGeometry args={[.78,.72,.1]} />
        <meshStandardMaterial color="#292b31" roughness={.72} />
      </mesh>
      {[[-.28,.25,-.29],[.28,.25,-.29],[-.28,.25,.17],[.28,.25,.17]].map(position => (
        <mesh key={position.join(',')} position={position} castShadow>
          <boxGeometry args={[.07,.5,.07]} />
          <meshStandardMaterial color="#18191d" roughness={.8} />
        </mesh>
      ))}
    </group>
  )
}

function Person({
  person,
  selected,
  targeted,
  focused,
  dimmed,
  focusPositionRef,
  handRaised,
  standing,
  walking,
  speaking,
  chatting,
  chatDirection,
  onScreenPosition,
  screenshotUrl,
  popup,
  onPick,
}) {
  const group = useRef()
  const body = useRef()
  const head = useRef()
  const mouth = useRef()
  const laptop = useRef()
  const laptopScreen = useRef()
  const laptopPrimaryBar = useRef()
  const laptopSecondaryBar = useRef()
  const laptopActivityPanel = useRef()
  const screenTexture = useScreenshotTexture(screenshotUrl)
  const raisedArm = useRef()
  const rightHand = useRef()
  const leftArm = useRef()
  const leftHand = useRef()
  const leftLeg = useRef()
  const rightLeg = useRef()
  const leftEye = useRef()
  const rightEye = useRef()
  const leftPupil = useRef()
  const rightPupil = useRef()
  const initial = useMemo(() => new THREE.Vector3(...person.position), [person.position])
  const target = useMemo(() => new THREE.Vector3(0, .62, 3.7), [])
  const walkProgress = useRef(0)

  useFrame(({ camera, clock }, delta) => {
    if (!group.current) return

    const t = clock.elapsedTime
    const g = group.current
    let stride = 0
    const presentingLaptop = person.hasLaptop && (walking || selected)
    const showingLaptop = presentingLaptop && selected
    const seatedAndWorking = !walking && !standing && !selected
    const attentionCycle = (t + person.id * 2.73) % 15
    const lookingAtLaptop = seatedAndWorking && attentionCycle < 6
    const lookingAtSpeaker = seatedAndWorking && attentionCycle >= 6 && attentionCycle < 11
    const lookingAround = seatedAndWorking && attentionCycle >= 11
    const actorScale = THREE.MathUtils.damp(
      g.scale.x,
      presentingLaptop ? .96 : person.scale,
      6,
      delta
    )
    g.scale.setScalar(actorScale)

    if (walking) {
      walkProgress.current = Math.min(1, walkProgress.current + delta * .34)
      const stand = Math.min(1, walkProgress.current / .17)
      const travel = Math.max(0, Math.min(1, (walkProgress.current - .17) / .83))
      const e = 1 - Math.pow(1 - travel, 3)
      g.position.lerpVectors(initial, target, e)
      g.position.y = THREE.MathUtils.lerp(initial.y, target.y, e)
      stride = travel > 0 && travel < .98 ? Math.sin(t * 10) * .34 : 0
      if (body.current) {
        body.current.position.y = THREE.MathUtils.lerp(-.1, 0, stand)
          + Math.abs(Math.sin(t * 10)) * .025 * (1 - e)
      }
    } else if (standing) {
      walkProgress.current = Math.min(1, walkProgress.current + delta * 1.8)
      const rise = 1 - Math.pow(1 - walkProgress.current, 3)
      g.position.set(
        initial.x,
        initial.y + .12 * rise,
        initial.z + .5 * rise
      )
      if (body.current) {
        body.current.position.y = THREE.MathUtils.lerp(-.1, 0, rise)
      }
    } else if (!selected) {
      walkProgress.current = 0
      // The chair is a separate fixed object. Resetting the actor never drags
      // furniture through the auditorium.
      g.position.copy(initial)
      if (body.current) body.current.position.y = -.1 + Math.sin(t * .9 + person.id) * .008
    } else if (body.current) {
      body.current.position.y = THREE.MathUtils.damp(body.current.position.y, 0, 7, delta)
    }

    if (leftLeg.current) leftLeg.current.rotation.x = THREE.MathUtils.damp(leftLeg.current.rotation.x, .18 + stride, 10, delta)
    if (rightLeg.current) rightLeg.current.rotation.x = THREE.MathUtils.damp(rightLeg.current.rotation.x, .18 - stride, 10, delta)
    if (leftArm.current) {
      const typing = Math.sin(t * 7.2 + person.id * .83) * .045
      const conversationalGesture = showingLaptop
        ? -.95
        : seatedAndWorking
        ? -.58 + typing + (chatting ? Math.sin(t * 2.8 + person.id * .9) * .12 : 0)
        : -stride
      leftArm.current.rotation.x = THREE.MathUtils.damp(
        leftArm.current.rotation.x,
        conversationalGesture,
        10,
        delta
      )
      leftArm.current.rotation.z = THREE.MathUtils.damp(
        leftArm.current.rotation.z,
        showingLaptop
          ? -.48
          : chatting
            ? -.16 + Math.sin(t * 3.1 + person.id * .77) * .12
            : -.12 + Math.sin(t * 5.4 + person.id * .7) * .025,
        5,
        delta
      )
      leftArm.current.position.y = THREE.MathUtils.damp(
        leftArm.current.position.y,
        showingLaptop
          ? 1.75
          : 1.15 + (seatedAndWorking ? Math.sin(t * 7.2 + person.id * .83) * .014 : 0),
        7,
        delta
      )
      leftArm.current.position.z = THREE.MathUtils.damp(
        leftArm.current.position.z,
        showingLaptop ? .55 : -.02,
        7,
        delta
      )
    }
    if (leftHand.current) {
      leftHand.current.position.y = -.39
        + (seatedAndWorking ? Math.sin(t * 7.2 + person.id * .83) * .018 : 0)
    }

    if (body.current) {
      const breathing = Math.sin(t * 1.55 + person.id * .63)
      body.current.scale.y = 1 + breathing * .009
      body.current.rotation.z = THREE.MathUtils.damp(
        body.current.rotation.z,
        walking
          ? stride * .035
          : chatting
            ? chatDirection * .03 + Math.sin(t * 1.4 + person.id) * .01
            : Math.sin(t * .62 + person.id) * .012,
        4,
        delta
      )
      body.current.rotation.x = THREE.MathUtils.damp(
        body.current.rotation.x,
        walking ? 0 : Math.sin(t * .47 + person.id * .41) * .008,
        4,
        delta
      )
      body.current.rotation.y = THREE.MathUtils.damp(
        body.current.rotation.y,
        chatting ? chatDirection * .13 : 0,
        5,
        delta
      )
    }

    if (selected && head.current) {
      head.current.lookAt(camera.position)
    } else if (chatting && head.current) {
      head.current.rotation.y = THREE.MathUtils.damp(
        head.current.rotation.y,
        chatDirection * .54 + Math.sin(t * 1.4 + person.id) * .045,
        6,
        delta
      )
      head.current.rotation.x = Math.sin(t * 1.25 + person.id) * .025
      head.current.rotation.z = chatDirection * -.025
    } else if (head.current) {
      const attentionYaw = lookingAtSpeaker
        ? THREE.MathUtils.clamp(-person.position[0] * .018, -.2, .2)
        : lookingAround
          ? (person.id % 2 ? .24 : -.24)
          : Math.sin(person.id * 1.7) * .035
      const attentionPitch = lookingAtLaptop ? .085 : lookingAround ? -.015 : .01
      head.current.rotation.y = THREE.MathUtils.damp(
        head.current.rotation.y,
        attentionYaw,
        3.4,
        delta
      )
      head.current.rotation.x = THREE.MathUtils.damp(
        head.current.rotation.x,
        attentionPitch,
        3.4,
        delta
      )
      head.current.rotation.z = THREE.MathUtils.damp(head.current.rotation.z, 0, 4, delta)
    }

    // Eyes follow the current attention target, with only a tiny saccade.
    const attentionEyeX = chatting
      ? chatDirection * .012
      : lookingAtSpeaker
        ? THREE.MathUtils.clamp(-person.position[0] * .0014, -.012, .012)
        : lookingAround
          ? (person.id % 2 ? .012 : -.012)
          : 0
    const lookX = attentionEyeX + Math.sin(t * .72 + person.id * 1.73) * .004
    const lookY = (lookingAtLaptop ? -.01 : 0) + Math.sin(t * .51 + person.id * 1.13) * .003
    if (leftPupil.current) leftPupil.current.position.set(lookX, lookY, .022)
    if (rightPupil.current) rightPupil.current.position.set(lookX, lookY, .022)

    const blinkCycle = (t + person.id * .79) % 4.6
    const blinkProgress = (blinkCycle - 4.38) / .22
    const eyeOpen = blinkCycle < 4.38
      ? 1
      : Math.max(.08, Math.abs(blinkProgress * 2 - 1))
    if (leftEye.current) leftEye.current.scale.y = eyeOpen
    if (rightEye.current) rightEye.current.scale.y = eyeOpen

    if (speaking && mouth.current) {
      mouth.current.scale.y = 1 + Math.abs(Math.sin(t * 13)) * 2.6
    } else if (chatting && mouth.current) {
      const takingTurn = Math.sin(t * 1.9 + person.id * 2.1) > -.12
      mouth.current.scale.y = takingTurn
        ? 1 + Math.abs(Math.sin(t * 9 + person.id)) * 1.25
        : 1
    } else if (mouth.current) {
      mouth.current.scale.y = 1
    }

    if (laptop.current) {
      // Every attendee works from a laptop while seated. People assigned to
      // screen-share carry the same device forward when selected.
      laptop.current.visible = true
      laptop.current.position.x = THREE.MathUtils.damp(
        laptop.current.position.x,
        showingLaptop ? 0 : presentingLaptop ? -.38 : 0,
        7,
        delta
      )
      laptop.current.position.y = THREE.MathUtils.damp(
        laptop.current.position.y,
        showingLaptop ? 2.6 : presentingLaptop ? 1.08 : .9,
        7,
        delta
      )
      laptop.current.position.z = THREE.MathUtils.damp(
        laptop.current.position.z,
        showingLaptop ? 2.58 : presentingLaptop ? .48 : .38,
        7,
        delta
      )
      const laptopScale = THREE.MathUtils.damp(
        laptop.current.scale.x,
        showingLaptop ? 5 : presentingLaptop ? 1.05 : 1,
        7,
        delta
      )
      laptop.current.scale.setScalar(laptopScale)
      // At the stage the entire laptop turns toward the speaker as one rigid
      // object—keyboard deck, hinge, and display remain physically aligned.
      laptop.current.rotation.y = THREE.MathUtils.damp(
        laptop.current.rotation.y,
        showingLaptop ? Math.PI : 0,
        7,
        delta
      )
      laptop.current.rotation.x = seatedAndWorking
        ? Math.sin(t * 1.15 + person.id * .61) * .01
        : 0
    }

    // Independent scrolling, progress, and colour changes keep the devices
    // from looking like 48 copies of one frozen screen.
    const activityTime = t + person.id * 1.37
    if (laptopScreen.current) {
      const hue = (0.56 + (person.id % 7) * .035 + Math.sin(activityTime * .22) * .035) % 1
      laptopScreen.current.color.setHSL(hue, .68, dimmed ? .31 : .49)
    }
    if (laptopPrimaryBar.current) {
      laptopPrimaryBar.current.scale.x = .58 + Math.sin(activityTime * .73) * .32
    }
    if (laptopSecondaryBar.current) {
      laptopSecondaryBar.current.scale.x = .52 + Math.sin(activityTime * 1.07 + 1.8) * .38
    }
    if (laptopActivityPanel.current) {
      laptopActivityPanel.current.scale.y = .72 + Math.sin(activityTime * .91) * .24
      laptopActivityPanel.current.material.color.setHSL(
        (0.62 + (person.id % 5) * .055 + Math.sin(activityTime * .31) * .04) % 1,
        .61,
        dimmed ? .25 : .42
      )
    }

    if (raisedArm.current) {
      const raised = handRaised && !walking && !selected
      raisedArm.current.position.y = THREE.MathUtils.damp(
        raisedArm.current.position.y,
        raised
          ? 1.72
          : showingLaptop
            ? 1.75
            : 1.15 + (seatedAndWorking ? Math.sin(t * 7.7 + person.id * 1.11) * .014 : 0),
        7,
        delta
      )
      raisedArm.current.position.z = THREE.MathUtils.damp(
        raisedArm.current.position.z,
        showingLaptop ? .55 : -.02,
        7,
        delta
      )
      const wave = raised ? Math.sin(t * 3.4 + person.id) * .075 : 0
      raisedArm.current.rotation.z = THREE.MathUtils.damp(
        raisedArm.current.rotation.z,
        (raised
          ? -.06
          : showingLaptop
            ? .48
            : chatting
              ? .16 + Math.sin(t * 2.85 + person.id * .91) * .12
              : .12 + Math.sin(t * 5.8 + person.id) * .025) + wave,
        7,
        delta
      )
      raisedArm.current.rotation.x = THREE.MathUtils.damp(
        raisedArm.current.rotation.x,
        showingLaptop ? -.95 : raised ? stride : seatedAndWorking
          ? -.55 + Math.sin(t * 7.7 + person.id * 1.11) * .075
          : stride,
        10,
        delta
      )
      if (rightHand.current) {
        // The raised pose places the hand above the forearm. At rest it sits
        // below the forearm, over the keyboard, so the states read instantly.
        rightHand.current.position.y = THREE.MathUtils.damp(
          rightHand.current.position.y,
          raised
            ? .39
            : -.39 + (seatedAndWorking ? Math.sin(t * 7.7 + person.id * 1.11) * .018 : 0),
          12,
          delta
        )
      }
    }

    if (focused && focusPositionRef) {
      g.getWorldPosition(focusPositionRef.current)
      focusPositionRef.current.y += 1.2 * g.scale.y
    }

    // Feed DOM selection logic the live projected face position.
    if (onScreenPosition && group.current) {
      const p = new THREE.Vector3()
      group.current.getWorldPosition(p)
      p.y += 1.55
      p.project(camera)
      onScreenPosition(person.id, {
        x: p.x * .5 + .5,
        y: -p.y * .5 + .5,
      })
    }
  })

  const skin = SKINS[person.id % SKINS.length]
  const shirt = SHIRTS[person.id % SHIRTS.length]
  const displaySkin = dimmed ? '#6f5445' : skin
  const displayShirt = dimmed ? '#30333c' : shirt
  const displayPants = dimmed ? '#242832' : '#20242c'

  return (
    <>
      <Chair person={person} />
      <group
        ref={group}
        position={person.position}
        scale={person.scale}
        onClick={onPick ? event => { event.stopPropagation(); onPick(person.id) } : undefined}
      >
        {popup && (
          <Html position={[0,2.5,0]} center distanceFactor={11} zIndexRange={[15,10]}>
            <button
              className={`headPopup ${popup.tone}`}
              onClick={event => { event.stopPropagation(); onPick?.(person.id) }}
            >
              <strong>{popup.name}</strong>
              <span>{popup.text}</span>
              {popup.count > 1 && <em>{popup.count} concerns · click</em>}
            </button>
          </Html>
        )}
        {focused && (
          <mesh position={[0,.04,.04]} rotation={[-Math.PI / 2,0,0]}>
            <ringGeometry args={[.58,.72,40]} />
            <meshBasicMaterial color="#ffd58a" transparent opacity={.95} side={THREE.DoubleSide} />
          </mesh>
        )}
        {targeted && !selected && (
          <mesh position={[0,.035,.04]} rotation={[-Math.PI / 2,0,0]}>
            <ringGeometry args={[.46,.56,32]} />
            <meshBasicMaterial color="#a78bfa" transparent opacity={.9} side={THREE.DoubleSide} />
          </mesh>
        )}

        <group ref={body}>

      <mesh position={[0,1.15,-.02]} castShadow>
        <capsuleGeometry args={[.28,.58,6,12]} />
        <meshStandardMaterial
          color={displayShirt}
          roughness={.75}
          emissive={focused ? '#6b4316' : targeted ? '#30205c' : '#000000'}
          emissiveIntensity={focused ? .65 : targeted ? .75 : 0}
        />
      </mesh>

      <group ref={head} position={[0,1.78,-.06]}>
        <mesh castShadow scale={[1,1.08,1]}>
          <sphereGeometry args={[.245,20,16]} />
          <meshStandardMaterial
            color={displaySkin}
            roughness={.72}
            emissive={focused ? '#3a1f0c' : '#000000'}
            emissiveIntensity={focused ? .28 : 0}
          />
        </mesh>
        <mesh position={[0,.09,-.005]} scale={[1,.65,1]}>
          <sphereGeometry args={[.252,18,12,0,Math.PI*2,0,Math.PI/2]} />
          <meshStandardMaterial color={dimmed ? '#17171b' : '#171719'} roughness={.8} />
        </mesh>
        <group ref={leftEye} position={[-.078,.02,.238]}>
          <mesh scale={[1.35,.72,.45]}>
            <sphereGeometry args={[.04,10,8]} />
            <meshBasicMaterial color={dimmed ? '#8a8990' : '#f5f2ed'} />
          </mesh>
          <mesh ref={leftPupil} position={[0,0,.022]}>
            <sphereGeometry args={[.017,8,6]} />
            <meshBasicMaterial color={dimmed ? '#222228' : '#111'} />
          </mesh>
        </group>
        <group ref={rightEye} position={[.078,.02,.238]}>
          <mesh scale={[1.35,.72,.45]}>
            <sphereGeometry args={[.04,10,8]} />
            <meshBasicMaterial color={dimmed ? '#8a8990' : '#f5f2ed'} />
          </mesh>
          <mesh ref={rightPupil} position={[0,0,.022]}>
            <sphereGeometry args={[.017,8,6]} />
            <meshBasicMaterial color={dimmed ? '#222228' : '#111'} />
          </mesh>
        </group>
        <mesh position={[0,-.025,.258]} rotation={[Math.PI / 2,0,0]}>
          <coneGeometry args={[.035,.07,8]} />
          <meshStandardMaterial color={displaySkin} roughness={.72} />
        </mesh>
        <mesh ref={mouth} position={[0,-.1,.247]}>
          <boxGeometry args={[.1,.018,.014]} />
          <meshBasicMaterial color={dimmed ? '#472626' : '#6e2929'} />
        </mesh>
      </group>

      <mesh ref={leftLeg} position={[-.15,.58,-.08]} rotation={[.18,0,0]}>
        <capsuleGeometry args={[.105,.55,5,8]} />
        <meshStandardMaterial color={displayPants} roughness={.9} />
      </mesh>
      <mesh ref={rightLeg} position={[.15,.58,-.08]} rotation={[.18,0,0]}>
        <capsuleGeometry args={[.105,.55,5,8]} />
        <meshStandardMaterial color={displayPants} roughness={.9} />
      </mesh>

      <group ref={leftArm} position={[-.38,1.15,-.02]} rotation={[0,0,-.12]}>
        <mesh>
          <capsuleGeometry args={[.085,.48,5,8]} />
          <meshStandardMaterial color={displayShirt} roughness={.75} />
        </mesh>
        <mesh ref={leftHand} position={[0,-.39,0]} castShadow>
          <sphereGeometry args={[.105,12,10]} />
          <meshStandardMaterial color={displaySkin} roughness={.72} />
        </mesh>
      </group>
      <group ref={raisedArm} position={[.38,1.15,-.02]} rotation={[0,0,.12]}>
        <mesh>
          <capsuleGeometry args={[.085,.48,5,8]} />
          <meshStandardMaterial
            color={displayShirt}
            roughness={.75}
            emissive={!dimmed && handRaised ? '#2b1958' : '#000000'}
            emissiveIntensity={!dimmed && handRaised ? .8 : 0}
          />
        </mesh>
        <mesh ref={rightHand} position={[0,-.39,0]} castShadow>
          <sphereGeometry args={[.105,12,10]} />
          <meshStandardMaterial color={displaySkin} roughness={.72} />
        </mesh>
        {handRaised && (
          <mesh position={[0,.25,0]}>
            <torusGeometry args={[.105,.025,8,18]} />
            <meshBasicMaterial color={dimmed ? '#62547d' : '#a78bfa'} />
          </mesh>
        )}
      </group>

      <group ref={laptop} position={[0,.9,.38]}>
        {/* Thin lap-sized base with a distinct keyboard deck. */}
        <mesh position={[0,0,.02]} castShadow>
          <boxGeometry args={[.76,.038,.47]} />
          <meshStandardMaterial color="#626773" metalness={.72} roughness={.24} />
        </mesh>
        <mesh position={[0,.021,.065]} rotation={[-Math.PI / 2,0,0]}>
          <planeGeometry args={[.62,.2]} />
          <meshStandardMaterial color="#252a34" roughness={.68} />
        </mesh>
        {[[-.21,.025],[-.07,.025],[.07,.025],[.21,.025],[-.21,.1],[-.07,.1],[.07,.1],[.21,.1]].map((position, index) => (
          <mesh key={index} position={[position[0],.025,position[1]]}>
            <boxGeometry args={[.105,.012,.038]} />
            <meshStandardMaterial color="#11151d" roughness={.8} />
          </mesh>
        ))}
        {/* Trackpad sits closest to the attendee at the front edge. */}
        <mesh position={[0,.025,-.135]} rotation={[-Math.PI / 2,0,0]}>
          <planeGeometry args={[.22,.095]} />
          <meshStandardMaterial color="#858a94" metalness={.5} roughness={.36} />
        </mesh>
        <mesh position={[0,.025,.235]} rotation={[0,0,Math.PI / 2]}>
          <cylinderGeometry args={[.032,.032,.68,10]} />
          <meshStandardMaterial color="#353a44" metalness={.8} roughness={.25} />
        </mesh>

        {/* The lid pivots from the rear edge of the base like a real laptop. */}
        <group position={[0,.025,.23]} rotation={[.22,0,0]}>
          <mesh position={[0,.225,0]} castShadow>
            <boxGeometry args={[.76,.45,.038]} />
            <meshStandardMaterial color="#626773" metalness={.72} roughness={.24} />
          </mesh>
          {/* The display is mounted on the audience-facing inner surface. */}
          <group position={[0,.225,-.021]} rotation={[0,Math.PI,0]}>
            <mesh>
              <planeGeometry args={[.68,.36]} />
              <meshBasicMaterial ref={laptopScreen} color="#7667ff" toneMapped={false} />
            </mesh>
            {/* Presenting to the room replaces the idle UI with the real capture. */}
            {screenTexture && selected ? (
              <mesh position={[0,0,.006]}>
                <planeGeometry args={[SCREEN_W - .012,SCREEN_H - .012]} />
                <meshBasicMaterial map={screenTexture} toneMapped={false} />
              </mesh>
            ) : (
              <>
                <mesh ref={laptopPrimaryBar} position={[-.14,.085,.003]}>
                  <planeGeometry args={[.3,.06]} />
                  <meshBasicMaterial color="#d8d4ff" toneMapped={false} />
                </mesh>
                <mesh ref={laptopSecondaryBar} position={[-.18,-.025,.003]}>
                  <planeGeometry args={[.21,.035]} />
                  <meshBasicMaterial color="#b8b1ff" toneMapped={false} />
                </mesh>
                <mesh ref={laptopActivityPanel} position={[.14,-.05,.003]}>
                  <planeGeometry args={[.27,.15]} />
                  <meshBasicMaterial color="#4036b5" toneMapped={false} />
                </mesh>
              </>
            )}
            {!(screenTexture && selected) && [[-.27,-.135],[-.22,-.135],[-.17,-.135]].map((position, index) => (
              <mesh key={index} position={[position[0],position[1],.004]}>
                <circleGeometry args={[.015,10]} />
                <meshBasicMaterial
                  color={['#ff8b7d','#ffd166','#68d391'][(person.id + index) % 3]}
                  toneMapped={false}
                />
              </mesh>
            ))}
          </group>
          {/* From the stage, only the recognisable outer laptop lid is seen. */}
          <mesh position={[0,.225,.021]}>
            <circleGeometry args={[.065,20]} />
            <meshStandardMaterial color="#a8acb6" metalness={.78} roughness={.2} />
          </mesh>
        </group>
      </group>
        </group>
      </group>
    </>
  )
}

function CameraMotion({ gaze, focusMode }) {
  const { camera } = useThree()
  useFrame((_, delta) => {
    const tx = -(gaze.x - .5) * .07
    const ty = -(gaze.y - .5) * .045
    camera.rotation.y = THREE.MathUtils.damp(camera.rotation.y, tx, 4, delta)
    const basePitch = focusMode ? -.4 : -.3
    camera.rotation.x = THREE.MathUtils.damp(camera.rotation.x, basePitch + ty, 4, delta)
  })
  return null
}

function FocusSpotlight({ active, positionRef }) {
  const light = useRef()
  const target = useRef()

  useFrame((_, delta) => {
    if (!light.current || !target.current) return
    target.current.position.lerp(positionRef.current, 1 - Math.exp(-delta * 10))
    target.current.updateMatrixWorld()
    light.current.target = target.current
    light.current.intensity = THREE.MathUtils.damp(
      light.current.intensity,
      active ? 260 : 0,
      6,
      delta
    )
  })

  return (
    <>
      <object3D ref={target} />
      <spotLight
        ref={light}
        position={[0,12,6]}
        intensity={0}
        color="#fff0ce"
        distance={52}
        angle={Math.PI / 9}
        penumbra={.65}
        decay={1.7}
        castShadow
      />
    </>
  )
}

function Theatre({
  people,
  activeId,
  hoveredId,
  raisedIds,
  phase,
  speaking,
  gaze,
  onScreenPosition,
  screenshotUrl,
  popups,
  onPick,
}) {
  const focusMode = activeId != null
  const focusPosition = useRef(new THREE.Vector3(0, 1.8, 0))
  const [chatterIds, setChatterIds] = useState(() => new Set())

  useEffect(() => {
    let timer
    let cancelled = false

    const planNextConversation = () => {
      const quietTime = 350 + Math.random() * 850
      timer = setTimeout(startConversation, quietTime)
    }

    const startConversation = () => {
      if (cancelled) return

      const preferredSize = Math.random() < .7 ? 2 : 3
      const sizes = preferredSize === 3 ? [3, 2] : [2]
      let possibleGroups = []

      for (const size of sizes) {
        for (const row of new Set(people.map(person => person.row))) {
          const rowPeople = people
            .filter(person => person.row === row)
            .sort((a, b) => a.seat - b.seat)
          for (let start = 0; start <= rowPeople.length - size; start += 1) {
            const group = rowPeople.slice(start, start + size)
            if (group.every(person => !raisedIds.has(person.id))) possibleGroups.push(group)
          }
        }
        if (possibleGroups.length) break
      }

      if (!possibleGroups.length) {
        planNextConversation()
        return
      }

      const group = possibleGroups[Math.floor(Math.random() * possibleGroups.length)]
      setChatterIds(new Set(group.map(person => person.id)))

      const conversationTime = 3800 + Math.random() * 2600
      timer = setTimeout(() => {
        if (cancelled) return
        setChatterIds(new Set())
        planNextConversation()
      }, conversationTime)
    }

    setChatterIds(new Set())
    planNextConversation()

    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [people, raisedIds])

  const chatDirections = useMemo(() => {
    const directions = new Map()
    const chatters = people
      .filter(person => chatterIds.has(person.id))
      .sort((a, b) => a.position[0] - b.position[0])

    for (let index = 0; index < chatters.length; index += 1) {
      const person = chatters[index]
      const partner = index === chatters.length - 1
        ? chatters[index - 1]
        : chatters[index + 1]
      directions.set(person.id, Math.sign(partner.position[0] - person.position[0]) || 1)
    }
    return directions
  }, [chatterIds, people])

  return (
    <>
      <color attach="background" args={['#050507']} />
      <fog attach="fog" args={['#050507', 15, 42]} />

      <hemisphereLight intensity={focusMode ? .5 : 1.7} color="#c8ceff" groundColor="#17120d" />
      <spotLight position={[0,9,5]} intensity={focusMode ? 0 : 105} distance={42} angle={Math.PI/3.7} penumbra={.55} castShadow />
      <pointLight position={[-11,4,-5]} intensity={focusMode ? 0 : 28} color="#6655ff" distance={30} />
      <pointLight position={[11,5,-9]} intensity={focusMode ? 0 : 20} color="#ff8844" distance={30} />
      <FocusSpotlight active={focusMode} positionRef={focusPosition} />

      <mesh rotation={[-Math.PI/2,0,0]} position={[0,0,-5]} receiveShadow>
        <planeGeometry args={[36,38]} />
        <meshStandardMaterial color="#151619" roughness={.88} />
      </mesh>

      <mesh position={[0,.3,5.4]} castShadow receiveShadow>
        <boxGeometry args={[11,.6,3.5]} />
        <meshStandardMaterial color="#26262a" roughness={.7} />
      </mesh>

      {/* Low tier platforms make the depth of the auditorium readable and keep
          rear faces visible from the speaker's raised point of view. */}
      {[1,-2.2,-5.5,-8.8,-12.1,-15.4].map((z, row) => (
        <group key={z}>
          <mesh position={[0,row * .12 - .08,z]} receiveShadow>
            <boxGeometry args={[32,.16,2.4]} />
            <meshStandardMaterial color={row % 2 ? '#121318' : '#17181d'} roughness={.92} />
          </mesh>
          <mesh position={[0,row * .12 + .007,z]} receiveShadow>
            <boxGeometry args={[1.2,.014,2.4]} />
            <meshStandardMaterial color="#292532" roughness={.8} />
          </mesh>
        </group>
      ))}

      {people.map(p => (
        <Person
          key={p.id}
          person={p}
          selected={activeId === p.id && phase === 'asking'}
          targeted={hoveredId === p.id}
          focused={activeId === p.id}
          dimmed={focusMode && activeId !== p.id}
          focusPositionRef={focusPosition}
          handRaised={raisedIds.has(p.id)}
          standing={activeId === p.id && phase === 'standing'}
          walking={activeId === p.id && phase === 'walking'}
          speaking={activeId === p.id && speaking}
          chatting={chatterIds.has(p.id)}
          chatDirection={chatDirections.get(p.id) ?? 0}
          onScreenPosition={onScreenPosition}
          screenshotUrl={activeId === p.id ? screenshotUrl : null}
          popup={popups?.get(p.id) ?? null}
          onPick={onPick}
        />
      ))}

      <CameraMotion gaze={gaze} focusMode={focusMode} />
      <Environment preset="warehouse" environmentIntensity={focusMode ? .05 : .18} />
    </>
  )
}

export default function AudienceScene({
  gaze,
  activeId,
  hoveredId,
  raisedIds,
  phase,
  speaking,
  onScreenPosition,
  screenshotUrl,
  popups,
  onPick,
}) {
  const people = useMemo(() => {
    const rows = [
      { z:1, n:6, gap:2.25, y:0, s:1.22 },
      { z:-2.2, n:8, gap:2.35, y:.12, s:1.18 },
      { z:-5.5, n:8, gap:2.45, y:.24, s:1.14 },
      { z:-8.8, n:8, gap:2.55, y:.36, s:1.1 },
      { z:-12.1, n:8, gap:2.65, y:.48, s:1.06 },
      { z:-15.4, n:10, gap:2.75, y:.6, s:1.02 },
    ]
    const all = []
    let id = 0
    for (const [rowIndex, r] of rows.entries()) {
      for (let j=0;j<r.n;j++) {
        let x = (j-(r.n-1)/2) * r.gap
        // Preserve a central aisle and stagger neighbouring rows so faces do
        // not stack directly behind one another from the stage camera.
        x += x < 0 ? -.58 : .58
        if (rowIndex % 2) x += .18
        all.push({
          id,
          row:rowIndex,
          seat:j,
          position:[x,r.y,r.z],
          scale:r.s,
          // Everyone presents from their own laptop: the screen is where the
          // tester's screenshot is shown once they are called to the stage.
          hasLaptop:true,
        })
        id++
      }
    }
    return all
  }, [])

  return (
    <Canvas
      shadows
      dpr={[1,2]}
      camera={{ fov:58, position:[0,5.2,7], near:.1, far:100 }}
      gl={{ antialias:true, powerPreference:'high-performance' }}
    >
      <Theatre
        people={people}
        activeId={activeId}
        hoveredId={hoveredId}
        raisedIds={raisedIds}
        phase={phase}
        speaking={speaking}
        gaze={gaze}
        onScreenPosition={onScreenPosition}
        screenshotUrl={screenshotUrl}
        popups={popups}
        onPick={onPick}
      />
    </Canvas>
  )
}
