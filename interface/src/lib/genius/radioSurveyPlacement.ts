/**
 * Where the details of the selected smoke detector go on the radio map: at the edge of the map,
 * in the place that covers least of what the selection highlights.
 */

/** What a selection highlights on the map, in pixels from the upper left corner of the map */
export interface MapHighlight {
	/** Size of the map */
	width: number;
	height: number;
	/** The selected smoke detector (`main`) and the ones it has a link with, each with its label */
	boxes: { x1: number; y1: number; x2: number; y2: number; main: boolean }[];
	/** The links of the selected smoke detector */
	lines: { x1: number; y1: number; x2: number; y2: number }[];
}

export interface Placement {
	/** Name of the place, e.g. `top-right`; `manual`: where the user moved the details */
	key: string;
	x: number;
	y: number;
	/** How much of the highlighted part the details cover there; 0: nothing */
	cost: number;
}

const MARGIN = 8;
/** The places, in the order of preference among equally good ones */
const PLACES: [string, 'left' | 'center' | 'right', 'top' | 'middle' | 'bottom'][] = [
	['top-right', 'right', 'top'],
	['bottom-right', 'right', 'bottom'],
	['top-left', 'left', 'top'],
	['bottom-left', 'left', 'bottom'],
	['middle-right', 'right', 'middle'],
	['middle-left', 'left', 'middle'],
	['top-center', 'center', 'top'],
	['bottom-center', 'center', 'bottom']
];
const COST_SELECTED = 6; // per pixel² of the selected smoke detector
const COST_NODE = 3; // per pixel² of a smoke detector it has a link with
const COST_LINE = 10; // per pixel of a link

interface Rect {
	x1: number;
	y1: number;
	x2: number;
	y2: number;
}

function overlap(a: Rect, b: Rect): number {
	const w = Math.min(a.x2, b.x2) - Math.max(a.x1, b.x1);
	const h = Math.min(a.y2, b.y2) - Math.max(a.y1, b.y1);
	return w > 0 && h > 0 ? w * h : 0;
}

/** Length of the part of a line that lies inside a rectangle (Liang-Barsky) */
function lengthInside(line: Rect, rect: Rect): number {
	const dx = line.x2 - line.x1;
	const dy = line.y2 - line.y1;
	let from = 0;
	let to = 1;
	const edges: [number, number][] = [
		[-dx, line.x1 - rect.x1],
		[dx, rect.x2 - line.x1],
		[-dy, line.y1 - rect.y1],
		[dy, rect.y2 - line.y1]
	];
	for (const [p, q] of edges) {
		if (p === 0) {
			if (q < 0) return 0;
			continue;
		}
		const t = q / p;
		if (p < 0) from = Math.max(from, t);
		else to = Math.min(to, t);
		if (from >= to) return 0;
	}
	return (to - from) * Math.hypot(dx, dy);
}

/** How much of the highlighted part a rectangle of the map covers; 0: nothing */
export function coverCost(highlight: MapHighlight, rect: Rect): number {
	let cost = 0;
	for (const box of highlight.boxes)
		cost += overlap(box, rect) * (box.main ? COST_SELECTED : COST_NODE);
	for (const line of highlight.lines) cost += lengthInside(line, rect) * COST_LINE;
	return Math.round(cost);
}

/** A place the user chose, moved back into the map where it sticks out */
export function manualPlace(
	highlight: MapHighlight,
	panel: { width: number; height: number },
	at: { x: number; y: number }
): Placement {
	const x = Math.round(Math.max(0, Math.min(at.x, highlight.width - panel.width)));
	const y = Math.round(Math.max(0, Math.min(at.y, highlight.height - panel.height)));
	const rect = { x1: x, y1: y, x2: x + panel.width, y2: y + panel.height };
	return { key: 'manual', x, y, cost: coverCost(highlight, rect) };
}

/**
 * The place for the details.
 *
 * @param highlight What the selection highlights
 * @param panel     Size of the details
 * @param current   The place the details are in now: kept if no other place is better
 * @param buttons   The buttons on the map: a place at the top goes below them where it would cover
 *                  them, and covering them costs as much as covering the selected smoke detector
 */
export function placeDetails(
	highlight: MapHighlight,
	panel: { width: number; height: number },
	current?: string,
	buttons?: Rect
): Placement {
	const xs = {
		left: MARGIN,
		center: (highlight.width - panel.width) / 2,
		right: highlight.width - panel.width - MARGIN
	};
	const ys = {
		top: MARGIN,
		middle: (highlight.height - panel.height) / 2,
		bottom: highlight.height - panel.height - MARGIN
	};
	let best: Placement | null = null;
	for (const [key, horizontal, vertical] of PLACES) {
		const x = Math.max(MARGIN, Math.round(xs[horizontal]));
		let y = Math.max(MARGIN, Math.round(ys[vertical]));
		const at = (top: number) => ({ x1: x, y1: top, x2: x + panel.width, y2: top + panel.height });
		if (buttons && vertical === 'top' && overlap(at(y), buttons) > 0) {
			const below = buttons.y2 + MARGIN;
			if (below + panel.height <= highlight.height) y = below;
		}
		const rect = at(y);
		const cost = coverCost(highlight, rect) + (buttons ? overlap(rect, buttons) * COST_SELECTED : 0);
		if (!best || cost < best.cost || (cost === best.cost && key === current))
			best = { key, x, y, cost };
	}
	return best as Placement;
}
