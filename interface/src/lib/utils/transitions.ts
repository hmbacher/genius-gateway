import { cubicOut, linear } from 'svelte/easing';
import { slide, type SlideParams, type TransitionConfig } from 'svelte/transition';

/**
 * Slides like `slide` and fades at an even pace over the whole time: the place opens fast, and
 * what appears gains its colour in it. The way out is the way in backwards - it fades where it
 * stands and closes at the end.
 *
 * The easing is for the slide only. With the easing on both, most of the fade would be over
 * with the first third of the time, and on the way out nothing of it would be seen.
 */
export function slideFade(
	node: Element,
	{ easing = cubicOut, ...params }: SlideParams = {}
): TransitionConfig {
	const config = slide(node, { ...params, easing: linear });
	const opacity = +getComputedStyle(node).opacity;
	return {
		...config,
		css: (t) => {
			const eased = easing(t);
			// "slide" sets an opacity of its own (full after a twentieth of the way) - the later one counts
			return `${config.css?.(eased, 1 - eased) ?? ''};opacity: ${t * opacity}`;
		}
	};
}
