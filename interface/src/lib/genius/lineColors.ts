/**
 * Colours of the alarm lines.
 *
 * The gateway proposes a colour for every alarm line - the next one of this table that no line has
 * yet - and the user may set any other. A line has the same colour in the light and in the dark
 * design: the table is made of colours that stand out from both grounds, and it keeps away from the
 * red of a fault and the amber of a weak spot.
 */

/** The table of the gateway (src/AlarmLinesService.h), in its order */
export const LINE_COLORS = [
	'#257de0', '#3fad1e', '#a30877', '#516000', '#6a37bf', '#04a19b', '#9e5cad', '#1746f4',
	'#8f791b', '#285994', '#b386e4', '#348757', '#006154', '#cb4afc', '#e22cc9', '#6e9b55'
] as const;

/** Grounds of the radio survey map in the light and in the dark design */
const LIGHT_GROUND = '#e8e8e8';
const DARK_GROUND = '#1c1c1c';
/** Below this contrast to a ground a colour is hard to see on it (the table keeps 2.3) */
const MIN_CONTRAST = 2;

export function isColor(text: string | undefined | null): text is string {
	return typeof text === 'string' && /^#[0-9a-f]{6}$/i.test(text);
}

function luminance(color: string): number {
	const channel = (index: number) => {
		const c = parseInt(color.slice(index, index + 2), 16) / 255;
		return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
	};
	return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

export function contrast(a: string, b: string): number {
	const [low, high] = [luminance(a), luminance(b)].sort((p, q) => p - q);
	return (high + 0.05) / (low + 0.05);
}

/** The designs a colour is hard to see in: 'light', 'dark' or both; empty if it is fine */
export function hardToSee(color: string): ('light' | 'dark')[] {
	if (!isColor(color)) return [];
	const designs: ('light' | 'dark')[] = [];
	if (contrast(color, LIGHT_GROUND) < MIN_CONTRAST) designs.push('light');
	if (contrast(color, DARK_GROUND) < MIN_CONTRAST) designs.push('dark');
	return designs;
}
