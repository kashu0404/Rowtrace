import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import { LABELS, rowsOf, sayRows, stepsByPart, type Change, type Graph, type GraphNode, type Rows, type View } from "./graph";
import { layout, type Route } from "./layout";
import { sketch } from "./sketch";

interface Props {
  graph: Graph;
  rows: Rows;
  view: View;
  picked: string | null;
  onPick: (id: string | null) => void;
}
interface Box { x: number; y: number; h: number }
interface Camera { x: number; y: number; zoom: number }

const SIZES = { overview: { width: 230, gapX: 76 }, steps: { width: 170, gapX: 44 }, files: { width: 230, gapX: 76 } };
const GAP_Y = 76;
const DOTS = 24; // space between the dots on the page
const MOST_STEPS = 3; // how many steps a file's card lists
const LANE = 24; // height of a lane that only has an arrow in it
const KINDS = { table: "Source table", part: "Made in this query", file: "Made in your files", made: "Made in this query", result: "Finished table", step: "" };

export default function Chart({ graph, rows, view, picked, onPick }: Props) {
  const { width, gapX } = SIZES[view];
  const canvas = useRef<HTMLElement>(null);
  const cards = useRef<Record<string, HTMLButtonElement | null>>({});
  const drag = useRef<{ x: number; y: number; startX: number; startY: number } | null>(null);
  const [boxes, setBoxes] = useState<Record<string, Box> | null>(null);
  const [middles, setMiddles] = useState<number[]>([]); // the middle of each lane
  const [camera, setCamera] = useState<Camera>({ x: 0, y: 0, zoom: 1 });
  const { places, routes } = useMemo(() => layout(graph), [graph]);

  // Cards are as tall as their text, so measure them first, then line them up in lanes.
  useLayoutEffect(() => {
    const lanes = Math.max(...Object.values(places).map((p) => p.lane), ...routes.map((r) => r?.lane ?? 0)) + 1;
    const heights = Array<number>(lanes).fill(LANE);
    for (const id in places) {
      const h = cards.current[id]!.offsetHeight;
      heights[places[id].lane] = Math.max(heights[places[id].lane], h);
    }
    const tops = heights.map((_, lane) => heights.slice(0, lane).reduce((sum, h) => sum + h + GAP_Y, 0));
    const next: Record<string, Box> = {};
    for (const id in places) {
      const { column, lane } = places[id];
      const h = cards.current[id]!.offsetHeight;
      next[id] = { x: column * (width + gapX), y: tops[lane] + (heights[lane] - h) / 2, h };
    }
    setBoxes(next);
    setMiddles(tops.map((top, lane) => top + heights[lane] / 2));
    const fitted = fit(next);
    // Too small to read: start at the left instead. "Fit" still shows everything.
    setCamera(fitted.zoom < 0.65 ? { x: 28, y: centre(next, 0.8), zoom: 0.8 } : fitted);
  }, [places, routes, width, gapX]);

  const bottom = (all: Record<string, Box>) => Math.max(...Object.values(all).map((b) => b.y + b.h));
  function centre(all: Record<string, Box>, zoom: number) {
    return (canvas.current!.clientHeight - 60 - bottom(all) * zoom) / 2 + 10; // 60 leaves room for the zoom bar
  }
  function fit(all: Record<string, Box>): Camera {
    const w = canvas.current!.clientWidth;
    const right = Math.max(...Object.values(all).map((b) => b.x)) + width;
    const room = [(w - 56) / right, (canvas.current!.clientHeight - 150) / bottom(all)];
    const zoom = Math.max(0.2, Math.min(1, ...room));
    return { x: (w - right * zoom) / 2, y: centre(all, zoom), zoom };
  }
  function zoomBy(factor: number, at?: { x: number; y: number }) {
    setCamera((c) => {
      const zoom = Math.max(0.2, Math.min(2.5, c.zoom * factor));
      const { x, y } = at ?? { x: canvas.current!.clientWidth / 2, y: canvas.current!.clientHeight / 2 };
      return { x: x - ((x - c.x) * zoom) / c.zoom, y: y - ((y - c.y) * zoom) / c.zoom, zoom };
    });
  }

  // React can't cancel wheel events, and without that the whole page would scroll or zoom.
  useEffect(() => {
    const element = canvas.current!;
    function onWheel(event: WheelEvent) {
      event.preventDefault();
      const { left, top } = element.getBoundingClientRect();
      // Pinching on a trackpad arrives as a wheel event with ctrlKey set.
      if (event.ctrlKey || event.metaKey) {
        zoomBy(Math.exp(-event.deltaY / 150), { x: event.clientX - left, y: event.clientY - top });
      } else setCamera((c) => ({ ...c, x: c.x - event.deltaX, y: c.y - event.deltaY }));
    }
    element.addEventListener("wheel", onWheel, { passive: false });
    return () => element.removeEventListener("wheel", onWheel);
  }, []);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onPick(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onPick]);

  // Bring the picked card into view if it's off the canvas.
  useEffect(() => {
    const box = picked ? boxes?.[picked] : undefined;
    if (!box) return;
    const { clientWidth: w, clientHeight: h } = canvas.current!;
    setCamera((c) => {
      const left = c.x + box.x * c.zoom, top = c.y + box.y * c.zoom;
      const inView = left >= 0 && top >= 0 && left + width * c.zoom <= w && top + box.h * c.zoom <= h;
      if (inView) return c;
      return { ...c, x: w / 2 - (box.x + width / 2) * c.zoom, y: h / 2 - (box.y + box.h / 2) * c.zoom };
    });
  }, [picked, boxes, width]);

  function onPointerDown(event: PointerEvent<HTMLElement>) {
    if ((event.target as Element).closest("button, .zoom")) return;
    drag.current = { x: event.clientX - camera.x, y: event.clientY - camera.y, startX: event.clientX, startY: event.clientY };
    event.currentTarget.setPointerCapture(event.pointerId);
  }
  function onPointerMove(event: PointerEvent) {
    const from = drag.current;
    if (from) setCamera((c) => ({ ...c, x: event.clientX - from.x, y: event.clientY - from.y }));
  }
  function onPointerUp(event: PointerEvent) {
    const from = drag.current;
    drag.current = null;
    // A click on empty canvas, not a drag, clears the selection.
    if (from && Math.hypot(event.clientX - from.startX, event.clientY - from.startY) < 4) onPick(null);
  }

  return (
    <main
      ref={canvas}
      className="canvas"
      style={{ backgroundSize: `${DOTS * camera.zoom}px ${DOTS * camera.zoom}px`, backgroundPosition: `${camera.x}px ${camera.y}px` }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={() => (drag.current = null)}
    >
      <div className="world" style={{ transform: `translate(${camera.x}px, ${camera.y}px) scale(${camera.zoom})` }}>
        {boxes && view === "steps" && <Blocks graph={graph} boxes={boxes} width={width} />}
        {Object.entries(graph.nodes).map(([id, node]) => (
          <button
            key={id}
            ref={(element) => { cards.current[id] = element; }}
            className={`card ${node.type}${id === picked ? " picked" : ""}`}
            style={{ width, left: boxes?.[id]?.x, top: boxes?.[id]?.y }}
            title={node.type === "step" ? node.detail : node.title}
            onClick={() => onPick(id)}
          >
            <CardText node={node} />
            <RowsOut count={rowsOf(graph, id, rows)} />
          </button>
        ))}
        {boxes && <Arrows graph={graph} boxes={boxes} width={width} picked={view === "files" ? picked : null} routes={routes} middles={middles} step={width + gapX} />}
      </div>
      <div className="zoom">
        <button aria-label="Zoom out" onClick={() => zoomBy(1 / 1.2)}>−</button>
        <output>{Math.round(camera.zoom * 100)}%</output>
        <button aria-label="Zoom in" onClick={() => zoomBy(1.2)}>+</button>
        <button onClick={() => boxes && setCamera(fit(boxes))}>Fit</button>
      </div>
    </main>
  );
}

function CardText({ node }: { node: GraphNode }) {
  if (node.type === "step") {
    return (
      <>
        <b>{node.title}</b>
        <code>{node.detail}</code>
        {node.changes.map((change) => <span key={change} className={`effect ${change}`}>{LABELS[change]}</span>)}
      </>
    );
  }
  const steps = "steps" in node ? node.steps ?? [] : [];
  const listed = "file" in node ? steps.slice(0, MOST_STEPS) : steps;
  const isLinked = node.type === "table" && node.makers?.length === 1;
  return (
    <>
      <small>{KINDS[isLinked ? "file" : node.type]}</small>
      <b>{node.title}</b>
      {listed.map((step, i) => (
        <span key={i} className="line">
          <Dots changes={step.changes} />{step.title}: {step.detail}
        </span>
      ))}
      {steps.length > listed.length && <span className="line">and {steps.length - listed.length} more</span>}
      {"problem" in node && node.problem && <span className="line drops">Can't be read</span>}
    </>
  );
}

/** A tag on the bottom edge of a card, with the rows that come out of it. */
function RowsOut({ count }: { count?: number }) {
  if (count === undefined) return null;
  return <span className={count === 0 ? "rows none" : "rows"}>{sayRows(count)}</span>;
}

/** One dot for each thing a step can do to the rows. */
function Dots({ changes }: { changes: Change[] }) {
  return changes.map((change) => <i key={change} className={`dot ${change}`} title={LABELS[change]} />);
}

interface Drawn { graph: Graph; boxes: Record<string, Box>; width: number }

function curve(x1: number, y1: number, x2: number, y2: number) {
  const bend = Math.max(20, (x2 - x1) / 2);
  return `C${x1 + bend} ${y1} ${x2 - bend} ${y2} ${x2} ${y2}`;
}

/** A block behind the steps of each named part. */
function Blocks({ graph, boxes, width }: Drawn) {
  return stepsByPart(graph).map(([part, steps]) => {
    const inside = steps.map(([id]) => boxes[id]).filter(Boolean);
    if (!inside.length) return null;
    const left = Math.min(...inside.map((b) => b.x)) - 14;
    const top = Math.min(...inside.map((b) => b.y)) - 38;
    const right = Math.max(...inside.map((b) => b.x)) + width + 14;
    const low = Math.max(...inside.map((b) => b.y + b.h)) + 16;
    return (
      <div key={part} className="block" style={{ left, top, width: right - left, height: low - top }}>
        {part === graph.nodes.result.part ? "Final query" : part}
      </div>
    );
  });
}

interface DrawnArrows extends Drawn {
  picked: string | null; // fade the arrows that don't touch this card
  routes: (Route | undefined)[];
  middles: number[];
  step: number; // from one column to the next
}

/** Arrows that look drawn by hand. */
function Arrows({ graph, boxes, width, picked, routes, middles, step }: DrawnArrows) {
  return (
    <svg className="arrows" width="1" height="1" aria-hidden="true">
      {graph.edges.map(([from, to], i) => {
        const a = boxes[from], b = boxes[to];
        if (!a || !b) return null;
        const x1 = a.x + width + 5, y1 = a.y + a.h / 2, x2 = b.x - 6, y2 = b.y + b.h / 2;
        const route = routes[i];
        let line = `M${x1} ${y1}`;
        if (route) {
          // Run along an empty lane, so the arrow doesn't cross the cards in between.
          const y = middles[route.lane];
          line += curve(x1, y1, route.first * step, y) + `L${route.last * step + width} ${y}`;
          line += curve(route.last * step + width, y, x2, y2);
        } else line += curve(x1, y1, x2, y2);
        const head = `M${x2 - 11} ${y2 - 8}L${x2} ${y2}L${x2 - 11} ${y2 + 8}`;
        const faded = picked !== null && picked !== from && picked !== to;
        return <path key={`${from} ${to}`} className={faded ? "faded" : undefined} d={`${sketch(line, i + 1)} ${sketch(head, i + 1, 0.6)}`} />;
      })}
    </svg>
  );
}
