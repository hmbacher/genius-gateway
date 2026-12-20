/** Colours as #rrggbb */

export function isColor(text: string | undefined | null): text is string {
	return typeof text === 'string' && /^#[0-9a-f]{6}$/i.test(text);
}

/** Relative luminance of a colour, 0 (black) to 1 (white) */
export function luminance(color: string): number {
	const channel = (index: number) => {
		const c = parseInt(color.slice(index, index + 2), 16) / 255;
		return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
	};
	return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

/** Contrast of two colours, 1 (none) to 21 (black on white) */
export function contrast(a: string, b: string): number {
	const [low, high] = [luminance(a), luminance(b)].sort((p, q) => p - q);
	return (high + 0.05) / (low + 0.05);
}
