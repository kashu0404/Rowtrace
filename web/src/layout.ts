import type { Graph } from "./graph";

export interface Place {
  column: number;
  lane: number;
}

/** The empty lane that a long arrow runs along, and the columns it passes. */
export interface Route {
  lane: number;
  first: number;
  last: number;
}
export interface Layout {
  places: Record<string, Place>;
  routes: (Route | undefined)[]; // one for each arrow. Most go straight there and don't need one.
}

/** Decide which column and lane each card goes in. The finished table is always on the right. */
export function layout({ nodes, edges }: Graph): Layout {
  const ids = Object.keys(nodes);
  const into = (id: string) => edges.filter((e) => e[1] === id).map((e) => e[0]);
  const outOf = (id: string) => edges.filter((e) => e[0] === id).map((e) => e[1]);

  // Count columns back from the end, so each card sits just before the one that uses it.
  const stepsLeft: Record<string, number> = {};
  const distance = (id: string): number =>
    (stepsLeft[id] ??= Math.max(-1, ...outOf(id).map(distance)) + 1);
  const furthest = Math.max(...ids.map(distance));
  const column = (id: string) => furthest - stepsLeft[id];

  // Walk back from the finished table. The main path stays in one lane, and each joined
  // table gets the nearest lane below that has room.
  const lane: Record<string, number> = {};
  const taken: [number, number][][] = []; // for each lane, the column ranges in use
  const straight = new Set<string>(); // arrows that already have their lane to themselves
  function findLane(first: number, last: number, wanted: number) {
    let l = wanted;
    while ((taken[l] ??= []).some(([a, b]) => first <= b && a <= last)) l++;
    taken[l].push([first, last]);
    return l;
  }
  function place(id: string, wanted: number) {
    if (id in lane) return;
    const chain: string[] = [];
    for (let next: string | undefined = id; next && !(next in lane); next = into(next)[0]) chain.push(next);
    const l = findLane(column(chain[chain.length - 1]), column(id), wanted);
    chain.slice(1).forEach((from, i) => straight.add(JSON.stringify([from, chain[i]])));
    for (const card of chain) lane[card] = l;
    for (const card of chain) for (const other of into(card).slice(1)) place(other, l + 1);
  }
  place("result", 0);
  for (const id of [...ids].reverse()) place(id, 0); // parts that nothing reads from

  const routes = edges.map((edge) => {
    const [from, to] = edge;
    const first = column(from) + 1, last = column(to) - 1;
    if (first > last || straight.has(JSON.stringify(edge))) return undefined;
    return { lane: findLane(first, last, Math.min(lane[from], lane[to])), first, last };
  });
  const places = Object.fromEntries(ids.map((id) => [id, { column: column(id), lane: lane[id] }]));
  return { places, routes };
}
