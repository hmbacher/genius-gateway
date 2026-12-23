/**
 * Colours of the alarm lines.
 *
 * The gateway proposes a colour for every alarm line - the next one of this table that no line has
 * yet - and the user may set any other. A line has the same colour in the light and in the dark
 * design: the table is made of colours that stand out from both grounds, and it keeps away from the
 * red of a fault and the amber of a weak spot.
 */

import { contrast, isColor } from '$lib/utils/color';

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

export { isColor } from '$lib/utils/color';

/** The designs a colour is hard to see in: 'light', 'dark' or both; empty if it is fine */
export function hardToSee(color: string): ('light' | 'dark')[] {
	if (!isColor(color)) return [];
	const designs: ('light' | 'dark')[] = [];
	if (contrast(color, LIGHT_GROUND) < MIN_CONTRAST) designs.push('light');
	if (contrast(color, DARK_GROUND) < MIN_CONTRAST) designs.push('dark');
	return designs;
}

/** What the colour picker says about a colour that is hard to see; empty if it is fine */
export function hardToSeeWarning(color: string): string {
	const designs = hardToSee(color);
	if (designs.length === 0) return '';
	return designs.length === 2
		? 'Hard to see in the light and in the dark design.'
		: `Hard to see in the ${designs[0]} design.`;
}
