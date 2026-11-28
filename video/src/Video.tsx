import { Audio } from "@remotion/media";
import type { ReactNode } from "react";
import { AbsoluteFill, Easing, Img, interpolate, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import { CardView } from "./cards";
import { MapView } from "./maps";
import { assetSrc, type CardShot, type ImageShot, type MapShot, type RenderProps, type Scene, type SceneShot, type Shot } from "./props";
import { SceneView } from "./scenes";
import { COLORS, FADE_FRAMES, FONT } from "./theme";

// A scene zooms in by this share over its shot, as the ffmpeg render did.
const ZOOM_RANGE = 0.1;

const Backdrop = () => {
  const frame = useCurrentFrame();
  const x = Math.sin(frame / 90) * 30;
  const y = Math.cos(frame / 110) * 20;
  const circle = (size: number, color: string, opacity: number, place: object) => (
    <div style={{ position: "absolute", width: size, height: size, borderRadius: "50%", background: color, opacity, ...place }} />
  );
  return (
    <AbsoluteFill style={{ background: COLORS.background }}>
      {circle(900, COLORS.accent, 0.16, { right: -260 + x, top: -320 + y })}
      {circle(520, COLORS.highlight, 0.08, { left: -180 - x, bottom: -220 - y })}
    </AbsoluteFill>
  );
};

const CardScene = ({ shot }: { shot: CardShot }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill>
      <Backdrop />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", fontFamily: FONT, color: COLORS.text }}>
        <CardView card={shot.card} reveals={shot.reveals} frame={frame} fps={fps} />
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const ImageScene = ({ shot, length }: { shot: ImageShot; length: number }) => {
  const frame = useCurrentFrame();
  const scale = shot.zoom
    ? interpolate(frame, [0, length], [1, 1 + ZOOM_RANGE], { extrapolateRight: "clamp", easing: Easing.inOut(Easing.sin) })
    : 1;
  return (
    <AbsoluteFill style={{ background: COLORS.background, overflow: "hidden" }}>
      <Img
        src={assetSrc(shot.image)}
        style={{
          width: "100%",
          height: "100%",
          // Scenes fill the frame; maps, tables and steps keep all of their content in view.
          objectFit: shot.zoom ? "cover" : "contain",
          transform: `scale(${scale})`,
        }}
      />
    </AbsoluteFill>
  );
};

const VectorScene = ({ shot, before }: { shot: SceneShot; before: Scene[] }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill>
      <SceneView scene={shot.scene} before={before} frame={frame} fps={fps} frames={shot.frames} />
    </AbsoluteFill>
  );
};

const MapScene = ({ shot }: { shot: MapShot }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill style={{ background: COLORS.background, fontFamily: FONT }}>
      <MapView shot={shot} frame={frame} fps={fps} />
    </AbsoluteFill>
  );
};

const ShotView = ({ shot, length, before }: { shot: Shot; length: number; before: Scene[] }) => {
  if (shot.kind === "card") return <CardScene shot={shot} />;
  if (shot.kind === "scene") return <VectorScene shot={shot} before={before} />;
  if (shot.kind === "map") return <MapScene shot={shot} />;
  return <ImageScene shot={shot} length={length} />;
};

const FadeIn = ({ children }: { children: ReactNode }) => {
  const opacity = interpolate(useCurrentFrame(), [0, FADE_FRAMES], [0, 1], { extrapolateRight: "clamp" });
  return <AbsoluteFill style={{ opacity }}>{children}</AbsoluteFill>;
};

const Progress = ({ total }: { total: number }) => (
  <div
    style={{
      position: "absolute",
      left: 0,
      bottom: 0,
      height: 8,
      width: `${(useCurrentFrame() / total) * 100}%`,
      background: COLORS.cardAccent,
      opacity: 0.85,
    }}
  />
);

/** The scenes before the shot at index, in timeline order, skipping cards and maps between them. */
export const scenesBefore = (shots: Shot[], index: number) =>
  shots.slice(0, index).flatMap((shot) => (shot.kind === "scene" ? [shot.scene] : []));

export const Video = ({ shots, audio, durationInFrames }: RenderProps) => (
  <AbsoluteFill style={{ background: COLORS.background }}>
    {shots.map((shot, index) => {
      // Each shot stays a few frames past its end, under the next one's fade in.
      const length = shot.frames + (index < shots.length - 1 ? FADE_FRAMES : 0);
      return (
        <Sequence key={index} from={shot.from} durationInFrames={length}>
          {/* A scene is staged after the video's scenes before it, in the order of the timeline. */}
          <FadeIn><ShotView shot={shot} length={length} before={scenesBefore(shots, index)} /></FadeIn>
        </Sequence>
      );
    })}
    {audio.map((slot, index) => (
      // The sequence ends the slot on its frame, so no zone runs into the next one.
      <Sequence key={index} from={slot.from} durationInFrames={slot.frames} layout="none">
        <Audio src={assetSrc(slot.src)} />
      </Sequence>
    ))}
    <Progress total={durationInFrames} />
  </AbsoluteFill>
);
