import { loadFont } from "@remotion/fonts";
import { Composition, staticFile } from "remotion";
import fixture from "../fixtures/anecdote.props.json";
import { metadataOf, type RenderProps } from "./props";
import { FONT } from "./theme";
import { Video } from "./Video";

// Fonts ship in the bundle, so a render never reaches the network for them.
loadFont({ family: FONT, url: staticFile("fonts/AtkinsonHyperlegible-Regular.ttf"), weight: "400" });
loadFont({ family: FONT, url: staticFile("fonts/AtkinsonHyperlegible-Bold.ttf"), weight: "700" });

const defaults = fixture as RenderProps;

export const Root = () => (
  <Composition
    id="Video"
    component={Video}
    defaultProps={defaults}
    calculateMetadata={({ props }) => metadataOf(props)}
    {...metadataOf(defaults)}
  />
);
