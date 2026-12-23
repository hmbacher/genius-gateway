<script lang="ts">
	/**
	 * Colour picker: a row of proposed colours, any other colour from the colour dialog of the
	 * browser or as #rrggbb.
	 */
	import { untrack } from 'svelte';
	import { contrast, isColor } from '$lib/utils/color';
	import Check from '~icons/tabler/check';
	import Palette from '~icons/tabler/palette';
	import IconWarning from '~icons/tabler/alert-triangle';

	interface Props {
		/** The colour as #rrggbb */
		value: string;
		/** Colours to pick with one click */
		swatches: readonly string[];
		/** Colours that are taken already, with what has them: marked with a dot, and named once picked */
		taken?: Record<string, string>;
		id?: string;
		/** The value is no colour */
		invalid?: boolean;
		/** What to say about a colour that is taken, but better not used; empty for nothing */
		warn?: (color: string) => string;
	}

	let {
		value = $bindable(),
		swatches,
		taken = {},
		id = 'color-picker',
		invalid = $bindable(false),
		warn
	}: Props = $props();

	let text = $state(value);
	$effect(() => {
		// Follows the colour when it changes - not what is being typed, which is no colour until
		// its last character
		const color = value;
		untrack(() => {
			if (isColor(color) && color.toLowerCase() !== text.trim().toLowerCase()) text = color;
		});
	});

	function typed() {
		const candidate = text.trim().startsWith('#') ? text.trim() : '#' + text.trim();
		invalid = !isColor(candidate);
		if (!invalid) value = candidate.toLowerCase();
	}

	function pick(color: string) {
		value = color.toLowerCase();
		text = value;
		invalid = false;
	}

	const current = $derived(isColor(value) ? value.toLowerCase() : '');
	/** White or black, whichever reads better on the colour */
	const ink = (color: string) => (!isColor(color) || contrast(color, '#ffffff') >= 3 ? 'text-white' : 'text-black');
	const warning = $derived(current && warn ? warn(current) : '');
	/** What has the picked colour already */
	const owner = $derived(current ? taken[current] : undefined);
</script>

<div class="flex flex-col gap-3 pt-1" data-testid="color-picker">
	<div class="flex flex-wrap gap-2" role="radiogroup" aria-label="Proposed colours">
		{#each swatches as swatch (swatch)}
			{@const selected = current === swatch.toLowerCase()}
			{@const has = taken[swatch.toLowerCase()]}
			<button
				type="button"
				role="radio"
				aria-checked={selected}
				aria-label={has ? `Colour ${swatch}, the colour of ${has}` : `Colour ${swatch}`}
				class="swatch {selected ? 'selected' : ''}"
				style="background-color: {swatch}"
				data-testid="color-swatch"
				data-color={swatch}
				data-taken={has ? 'true' : undefined}
				onclick={() => pick(swatch)}
			>
				{#if selected}<Check class="h-4 w-4 {ink(swatch)}" />{:else if has}<span class="dot"></span>{/if}
			</button>
		{/each}
	</div>
	<div class="flex items-center gap-2">
		<label class="picker tooltip tooltip-right" data-tip="Any other colour" style="background-color: {current || 'transparent'}">
			<Palette class="h-5 w-5 {current ? ink(current) : ''}" />
			<input
				type="color"
				aria-label="Any other colour"
				value={current || '#000000'}
				oninput={(event) => pick((event.currentTarget as HTMLInputElement).value)}
			/>
		</label>
		<input
			{id}
			type="text"
			class="input input-bordered w-32 font-mono {invalid ? 'border-error border-2' : ''}"
			maxlength="7"
			spellcheck="false"
			autocomplete="off"
			placeholder="#rrggbb"
			bind:value={text}
			oninput={typed}
			data-testid="color-text"
		/>
	</div>
	{#if warning || owner}
		<div class="alert alert-warning items-start gap-2 p-2 text-left" role="note">
			<IconWarning class="mt-0.5 h-5 w-5 shrink-0" />
			<div class="flex min-w-0 flex-col text-sm">
				{#if owner}<span class="break-words" data-testid="color-taken">Also the colour of {owner}.</span>{/if}
				{#if warning}<span data-testid="color-warning">{warning}</span>{/if}
			</div>
		</div>
	{/if}
</div>

<style>
	.swatch {
		display: flex;
		align-items: center;
		justify-content: center;
		width: 1.75rem;
		height: 1.75rem;
		border-radius: 9999px;
		border: 2px solid transparent;
		cursor: pointer;
	}
	.swatch.selected {
		outline: 2px solid currentColor;
		outline-offset: 2px;
	}
	.swatch:focus-visible {
		outline: 2px solid currentColor;
		outline-offset: 2px;
	}
	.dot {
		width: 0.375rem;
		height: 0.375rem;
		border-radius: 9999px;
		background: rgb(255 255 255 / 0.85);
	}
	.picker {
		position: relative;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 2.5rem;
		height: 2.5rem;
		border-radius: 0.5rem;
		border: 1px solid color-mix(in oklab, currentColor 20%, transparent);
		cursor: pointer;
	}
	.picker input {
		position: absolute;
		inset: 0;
		opacity: 0;
		cursor: pointer;
	}
</style>
