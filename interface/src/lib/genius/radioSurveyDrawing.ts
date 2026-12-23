/**
 * Radio survey: the symbols and the look of the map (drawn with Cytoscape.js).
 *
 * A smoke detector is the web interface's own smoke detector icon on a disc with a ring. Icon and
 * ring have the colour of its alarm line - the same in the light and in the dark design - so the
 * smoke detectors of one line are told at a glance, wherever they sit on the map. The ring tells
 * its state: solid registered, dashed unknown, red (medium) fault, red (thick) alarm. Small signs
 * sit at its upper corners: fault or alarm at the right, weak spot at the left. A weak spot has a
 * thick amber ring around the ring of its state as well.
 */
import type { StylesheetJson } from 'cytoscape';
import logo from '$lib/assets/logo.png';
import {
	GATEWAY_NODE,
	gatewayLink,
	linkTip,
	rssiClass,
	type SurveyModule,
	type SurveyView
} from '$lib/genius/radioSurvey';
import { isColor } from '$lib/genius/lineColors';

export const ICON_LINE = 1.5; // line width of the symbols
export const FAULT_RING = 2.25; // ring of a fault: thicker than the plain ring, thinner than the alarm's
export const ALARM_RING = 3;
export const WEAK_RING = '#f5b301';
const WEAK_INK = '#1f2937';

export type MapPalette = {
	/** Ground the map is drawn on (the card) */
	surface: string;
	text: string;
	text2: string;
	node: string;
	unknown: string;
	unknownRing: string;
	red: string;
	alarmFill: string;
	link: string;
	select: string;
};

const LIGHT = {
	node: '#257de0',
	unknown: '#6b7280',
	unknownRing: '#9aa3af',
	red: '#dc3c3d',
	alarmFill: '#fde8e8',
	link: '#94a3b8',
	text2: '#6b7280',
	select: '#1f2937'
};
const DARK = {
	node: '#4c9cf0',
	unknown: '#9c9c9c',
	unknownRing: '#7a7a7a',
	red: '#eb6263',
	alarmFill: '#4a1d1d',
	link: '#6b7280',
	text2: '#9c9c9c',
	select: '#f3f4f6'
};

/** A CSS colour of the theme as #rrggbb (the map is drawn on a canvas and takes no oklch()). */
function resolveColor(css: string, fallback: string): string {
	try {
		const canvas = document.createElement('canvas');
		canvas.width = canvas.height = 1;
		const context = canvas.getContext('2d', { willReadFrequently: true });
		if (!context || !css) return fallback;
		context.fillStyle = fallback;
		context.fillStyle = css;
		context.fillRect(0, 0, 1, 1);
		const [r, g, b] = context.getImageData(0, 0, 1, 1).data;
		return '#' + [r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('');
	} catch {
		return fallback;
	}
}

/** The colours of the map for the design in use: ground and text of the theme, the rest fitted to it. */
export function currentPalette(ground?: Element | null): MapPalette {
	const styles = getComputedStyle(document.documentElement);
	const surface = resolveColor(
		ground ? getComputedStyle(ground).backgroundColor : styles.getPropertyValue('--color-base-200'),
		'#ffffff'
	);
	const text = resolveColor(styles.getPropertyValue('--color-base-content'), '#1f2937');
	const brightness =
		(parseInt(surface.slice(1, 3), 16) * 299 +
			parseInt(surface.slice(3, 5), 16) * 587 +
			parseInt(surface.slice(5, 7), 16) * 114) /
		1000;
	return { surface, text, ...(brightness < 128 ? DARK : LIGHT) };
}

// The smoke detector icon of the web interface (src/lib/assets/icons/smoke-detector-m.svg)
const DETECTOR_PATHS = [
	'm 1.017927,15.686472 c 0,-2.050553 4.9208545,-3.712855 10.991037,-3.712855 C 18.079146,11.973617 23,13.635919 23,15.686472 m 0,0 c 0,2.050552 -4.920854,3.712853 -10.991036,3.712854 -6.0701825,0 -10.991037,-1.662301 -10.991037,-3.712854',
	'M 7.5825276,9.1727389 V 11.814115',
	'M 16.589535,9.1319035 V 11.670989',
	'M 1.0048467,15.598874 H 1 V 8.2128548 C 1,6.1623016 5.9208544,4.5 11.991037,4.5 c 6.070182,5e-7 10.991036,1.662302 10.991036,3.7128548 v 7.4230062',
	'm 1,12.365327 c 0,-2.050553 4.9208544,-3.7128549 10.991037,-3.7128549 6.070182,5e-7 10.991036,1.6623019 10.991036,3.7128549',
	'm 2.4289546,15.675675 h 4.1823'
]
	.map((d) => `<path d="${d}"/>`)
	.join('');
// Tabler flame-filled and alert-circle-filled
const FLAME =
	'M10 2c0-.88 1.056-1.331 1.692-.722c1.958 1.876 3.096 5.995 1.75 9.12l-.08.174l.012.003c.625.133 1.203-.43 2.303-2.173l.14-.224a1 1 0 0 1 1.582-.153C18.733 9.46 20 12.402 20 14.295C20 18.56 16.409 22 12 22s-8-3.44-8-7.706c0-2.252 1.022-4.716 2.632-6.301l.605-.589c.241-.236.434-.43.618-.624C9.285 5.268 10 3.856 10 2';
const ALERT_CIRCLE =
	'M12 2c5.523 0 10 4.477 10 10a10 10 0 0 1-19.995.324L2 12l.004-.28C2.152 6.327 6.57 2 12 2m.01 13l-.127.007a1 1 0 0 0 0 1.986L12 17l.127-.007a1 1 0 0 0 0-1.986zM12 7a1 1 0 0 0-.993.883L11 8v4l.007.117a1 1 0 0 0 1.986 0L13 12V8l-.007-.117A1 1 0 0 0 12 7';
const TRIANGLE =
	'M10.363 3.591L2.257 17.125a1.914 1.914 0 0 0 1.636 2.871h16.214a1.914 1.914 0 0 0 1.636-2.87L13.637 3.59a1.914 1.914 0 0 0-3.274 0z';

const svg = (body: string, attributes = '') =>
	'data:image/svg+xml;utf8,' +
	encodeURIComponent(
		`<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 24 24"${attributes}>${body}</svg>`
	);

function symbol(color: string): string {
	return svg(
		DETECTOR_PATHS,
		` fill="none" stroke="${color}" stroke-width="${ICON_LINE}" stroke-linecap="round" stroke-linejoin="round"`
	);
}

/** A small sign for the corner of a symbol, on a disc in the colour of the ground so that links do not run through it. */
function sign(path: string, color: string, surface: string): string {
	return svg(
		`<circle cx="12" cy="12" r="12" fill="${surface}"/>` +
			`<path transform="translate(2.4 2.4) scale(0.8)" fill="${color}" d="${path}"/>`
	);
}

/** The sign of a weak spot: a warning triangle, dark on amber. */
function weakSign(surface: string): string {
	return svg(
		'<g transform="translate(2.4 2.9) scale(0.8)">' +
			`<path d="${TRIANGLE}" fill="none" stroke="${surface}" stroke-width="5" stroke-linejoin="round"/>` +
			`<path d="${TRIANGLE}" fill="${WEAK_RING}" stroke="${WEAK_INK}" stroke-width="1.7" stroke-linejoin="round"/>` +
			`<path d="M12 9v4M12 16h.01" fill="none" stroke="${WEAK_INK}" stroke-width="2.3" stroke-linecap="round"/></g>`
	);
}

/** The smoke detector icon in a colour (of an alarm line) */
export function detectorIcon(color: string): string {
	return symbol(color);
}

/**
 * The colour of the alarm line of a module; undefined if its line is not known or not on the list
 * of the gateway - it is drawn in the plain colours of the design then.
 */
export function lineColor(view: SurveyView, module: SurveyModule): string | undefined {
	if (!module.lineId) return undefined;
	const color = view.model.lines.find((line) => line.id === module.lineId)?.color;
	return isColor(color) ? color.toLowerCase() : undefined;
}

/** The line colours of the modules on screen */
export function lineColors(view: SurveyView): string[] {
	const colors = new Set<string>();
	for (const module of view.modules) {
		const color = lineColor(view, module);
		if (color) colors.add(color);
	}
	return [...colors];
}

export type MapIcons = {
	gateway: string;
	/** For a smoke detector whose alarm line has no colour */
	detector: string;
	/** In the ink of the text: for the legend, where the symbol stands for every alarm line */
	plain: string;
	unknown: string;
	alarm: string;
	flame: string;
	fault: string;
	weak: string;
};

/** The symbols in the colours of the design in use. */
export function buildIcons(palette: MapPalette): MapIcons {
	return {
		gateway: logo,
		detector: symbol(palette.node),
		plain: symbol(palette.text2),
		unknown: symbol(palette.unknown),
		alarm: symbol(palette.red),
		flame: sign(FLAME, palette.red, palette.surface),
		fault: sign(ALERT_CIRCLE, palette.red, palette.surface),
		weak: weakSign(palette.surface)
	};
}

/** Style of a symbol with its signs: the state at the upper right corner, the weak spot at the upper left. */
function withSigns(icon: string, right: string | null, left: string | null): Record<string, unknown> {
	const signs = [
		right && { image: right, x: '100%', dx: 12 },
		left && { image: left, x: '0%', dx: -12 }
	].filter(Boolean) as { image: string; x: string; dx: number }[];
	return {
		'background-image': [icon, ...signs.map((s) => s.image)],
		'background-width': ['68%', ...signs.map(() => '64%')],
		'background-height': ['68%', ...signs.map(() => '64%')],
		'background-position-x': ['50%', ...signs.map((s) => s.x)],
		'background-position-y': ['50%', ...signs.map(() => '0%')],
		'background-offset-x': [0, ...signs.map((s) => s.dx)],
		'background-offset-y': [0, ...signs.map(() => -12)],
		'background-clip': ['node', ...signs.map(() => 'none')],
		'background-image-containment': ['inside', ...signs.map(() => 'over')],
		'bounds-expansion': 20
	};
}

/**
 * @param colors The line colours on the map (lineColors()): a node with `color` is drawn in it
 */
export function mapStyle(palette: MapPalette, icons: MapIcons, colors: string[] = []): StylesheetJson {
	const inLineColor = (suffix: string, build: (icon: string, color: string) => Record<string, unknown>) =>
		colors.map((color) => ({
			selector: `node[color = "${color}"]${suffix}`,
			style: build(detectorIcon(color), color)
		}));
	const style = [
		{
			selector: 'node',
			style: {
				'background-color': palette.surface,
				'background-image': icons.detector,
				'background-width': '68%',
				'background-height': '68%',
				width: 34,
				height: 34,
				'border-width': ICON_LINE,
				'border-color': palette.node,
				label: 'data(label)',
				'font-size': 12,
				color: palette.text,
				'text-valign': 'bottom',
				'text-margin-y': 4,
				'text-wrap': 'wrap',
				'text-max-width': 110,
				'text-background-color': palette.surface,
				'text-background-opacity': 0.8,
				'text-background-padding': 1
			}
		},
		{
			selector: 'node[kind = "gw"]',
			style: {
				shape: 'round-rectangle',
				'background-image': icons.gateway,
				'background-opacity': 0,
				'background-width': '100%',
				'background-height': '100%',
				width: 61,
				height: 38,
				'border-width': 0
			}
		},
		{
			selector: 'node[kind = "unknown"]',
			style: {
				'background-image': icons.unknown,
				'border-color': palette.unknownRing,
				'border-style': 'dashed'
			}
		},
		// icon and ring in the colour of the alarm line, registered or not
		...inLineColor('', (icon, color) => ({ 'background-image': icon, 'border-color': color })),
		// a fault: the sign of the detector list and a ring in its red - the thick red ring is the alarm
		{
			selector: 'node[?fault]',
			style: {
				...withSigns(icons.detector, icons.fault, null),
				'border-color': palette.red,
				'border-width': FAULT_RING
			}
		},
		...inLineColor('[?fault]', (icon) => withSigns(icon, icons.fault, null)),
		{
			selector: 'node[?alarm]',
			style: {
				...withSigns(icons.alarm, icons.flame, null),
				'background-color': palette.alarmFill,
				'border-color': palette.red,
				'border-width': ALARM_RING
			}
		},
		// A weak spot: the triangle at the other corner and a thick amber ring around the ring of the
		// detector's state - so a fault or an alarm stays visible inside it.
		{
			selector: 'node[?flag]',
			style: {
				...withSigns(icons.detector, null, icons.weak),
				'outline-width': 4,
				'outline-color': WEAK_RING,
				'outline-offset': 0,
				'text-margin-y': 8
			}
		},
		{ selector: 'node[?flag][kind = "unknown"]', style: withSigns(icons.unknown, null, icons.weak) },
		...inLineColor('[?flag]', (icon) => withSigns(icon, null, icons.weak)),
		{ selector: 'node[?flag][?fault]', style: withSigns(icons.detector, icons.fault, icons.weak) },
		...inLineColor('[?flag][?fault]', (icon) => withSigns(icon, icons.fault, icons.weak)),
		{ selector: 'node[?flag][?alarm]', style: withSigns(icons.alarm, icons.flame, icons.weak) },
		{ selector: 'edge', style: { 'curve-style': 'straight', width: 1.5, 'line-color': palette.link } },
		// reported missing by the radio link supervision: the link is gone, a cross sits on it
		{
			selector: 'edge[?missing]',
			style: {
				'line-style': 'dashed',
				'line-color': palette.red,
				width: 2,
				label: '\u2715',
				'font-size': 13,
				'font-weight': 'bold',
				color: palette.red,
				'text-background-color': palette.surface,
				'text-background-opacity': 1,
				'text-background-padding': 1
			}
		},
		{
			selector: 'edge[kind = "gw"]',
			style: {
				width: 'data(width)',
				'line-color': 'data(color)',
				label: 'data(label)',
				'font-size': 10,
				color: palette.text2,
				'text-background-color': palette.surface,
				'text-background-opacity': 0.9,
				'text-background-padding': 1
			}
		},
		{ selector: '.dim', style: { opacity: 0.08, 'text-opacity': 0.25 } },
		{ selector: 'node.sel', style: { 'border-color': palette.select, 'border-width': 4 } }
	];
	return style as unknown as StylesheetJson;
}

export type MapElement = {
	group: 'nodes' | 'edges';
	data: Record<string, unknown>;
	position?: { x: number; y: number };
};

/** Nodes and edges of the view at the given places. */
export function mapElements(
	view: SurveyView,
	places: Record<string, { x: number; y: number }>,
	nowMs: number = Date.now()
): MapElement[] {
	const elements: MapElement[] = [
		{
			group: 'nodes',
			// No name below it: the logo says what it is
			data: { id: GATEWAY_NODE, label: '', kind: 'gw' },
			position: { ...(places[GATEWAY_NODE] ?? { x: 0, y: 0 }) }
		}
	];
	for (const m of view.modules) {
		elements.push({
			group: 'nodes',
			data: {
				id: m.id,
				label: m.name,
				kind: m.known ? 'own' : 'unknown',
				...(lineColor(view, m) ? { color: lineColor(view, m) } : {}),
				flag: m.id in view.flagged,
				alarm: m.alarm,
				fault: !m.alarm && m.faults.length > 0
			},
			position: { ...(places[m.id] ?? { x: 0, y: 0 }) }
		});
	}
	for (const m of view.modules) {
		// The weaker of the two directions; the tooltip names both
		const value = gatewayLink(m);
		if (value === null || m.rssi === null) continue;
		const signal = rssiClass(value);
		elements.push({
			group: 'edges',
			data: {
				id: `${GATEWAY_NODE}-${m.id}`,
				source: m.id,
				target: GATEWAY_NODE,
				kind: 'gw',
				color: signal.color,
				width: signal.width,
				label: String(value),
				tip:
					`Gateway hears ${m.name} at ${m.rssi} dBm` +
					(m.gwRssi !== null ? `, ${m.name} hears the gateway at ${m.gwRssi} dBm` : '') +
					` (${signal.name})`
			}
		});
	}
	for (const link of view.links) {
		elements.push({
			group: 'edges',
			data: {
				id: `${link.a}-${link.b}`,
				source: link.a,
				target: link.b,
				kind: 'mm',
				missing: link.missing,
				tip: linkTip(view, link, nowMs)
			}
		});
	}
	return elements;
}
