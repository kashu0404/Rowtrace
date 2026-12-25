import rough from "roughjs";

const generator = rough.generator();

/** Redraw an SVG path as if by hand. The seed keeps the wobble the same every time it's drawn. */
export function sketch(path: string, seed: number, roughness = 1): string {
  const drawing = generator.path(path, { seed, roughness, bowing: 1.5, preserveVertices: true });
  return generator.toPaths(drawing).map((part) => part.d).join(" ");
}
