<script lang="ts">
	import { getContext } from 'svelte';

	interface Props {
		/** The button, or the buttons, that apply the settings above */
		children?: import('svelte').Snippet;
		/** The line above the buttons. A card has it; a section inside a card - collapsible or not - has none */
		divider?: boolean;
		/** How far apart the column around the row puts its parts (the body of a card: 0.5rem) */
		gap?: string;
		/** Room the column around the row adds below it, to be taken back (a `fieldset`: 0.25rem) */
		tail?: string;
		class?: string;
	}

	// One row for the Apply button of every settings card, so that it sits the same everywhere: on the
	// right, 1rem below what it applies - with a line in between in a card - and 1rem above the lower edge
	const inCollapsible = getContext<boolean>('collapsible') ?? false;

	let { children, divider = !inCollapsible, gap = '0.5rem', tail = '0rem', class: className = '' }: Props = $props();
</script>

<div
	class="apply-row {className}"
	style="margin-top: calc(1rem - {gap}); margin-bottom: calc(0rem - {tail})"
	data-apply-row
	data-divider={divider}
>
	{#if divider}
		<div class="line" data-apply-line></div>
	{/if}
	<div class="flex flex-wrap justify-end gap-2">
		{@render children?.()}
	</div>
</div>

<style>
	/* 1rem below what it applies - less what the column around it adds - and nothing below: the body of a
	   card or of a collapsible section ends 1rem below its last part */
	.apply-row {
		width: 100%;
	}
	/* As the dividers of the style library: 0.125rem, a tenth of the text colour */
	.line {
		height: 0.125rem;
		margin-bottom: 1rem;
		background: color-mix(in oklab, var(--color-base-content) 10%, transparent);
	}
</style>
