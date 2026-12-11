import { slide, type SlideParams, type TransitionConfig } from 'svelte/transition';

/**
 * Slides like `slide` and fades over the whole way: what appears grows into its place and
 * gains its colour while it does, instead of being there in full from the first pixel on.
 */
export function slideFade(node: Element, params: SlideParams = {}): TransitionConfig {
	const config = slide(node, params);
	const opacity = +getComputedStyle(node).opacity;
	// "slide" sets an opacity of its own (full after a twentieth of the way) - the later one counts
	return {
		...config,
		css: (t, u) => `${config.css?.(t, u) ?? ''};opacity: ${t * opacity}`
	};
}
