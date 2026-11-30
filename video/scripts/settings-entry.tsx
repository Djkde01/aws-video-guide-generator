// A bundle entry only for scripts/scene-strip.mjs: one still composition per setting, every place filled.
import { loadFont } from "@remotion/fonts";
import { Composition, registerRoot, staticFile } from "remotion";
import { CATALOG } from "../src/catalog";
import { SettingView } from "../src/stage";
import { FONT } from "../src/theme";

loadFont({ family: FONT, url: staticFile("fonts/AtkinsonHyperlegible-Bold.ttf"), weight: "700" });

const Settings = () => (
  <>
    {CATALOG.settings.map((setting) => (
      <Composition key={setting.id} id={`setting-${setting.id}`} component={() => <SettingView setting={setting} />} width={1920} height={1080} fps={30} durationInFrames={1} />
    ))}
  </>
);

registerRoot(Settings);
