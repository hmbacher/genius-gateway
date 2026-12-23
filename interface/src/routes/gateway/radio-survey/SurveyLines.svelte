<script lang="ts">
	import type { Action } from 'svelte/action';
	import type { SurveyModel } from '$lib/genius/radioSurvey';
	import { isColor } from '$lib/genius/lineColors';
	import Adopt from '~icons/tabler/home-plus';
	import Edit from '~icons/tabler/pencil';
	import ShowAll from '~icons/tabler/filter-off';

	interface Props {
		/** The survey: its alarm lines and their smoke detectors */
		model: SurveyModel;
		/** Unknown smoke detectors are shown - without them an alarm line may have nothing to show */
		unknown: boolean;
		/** The ids of the alarm lines that are shown; none: all of them */
		chosen: number[];
		/** An alarm line was clicked: shown alone, with the others that are chosen, or not chosen any more */
		onToggle: (lineId: number) => void;
		/** Back to all alarm lines */
		onShowAll: () => void;
		/** Adopt an alarm line that is not registered (not offered without it) */
		onAdoptLine?: (lineId: number) => void;
		/** Edit a registered alarm line (not offered without it) */
		onEditLine?: (lineId: number) => void;
		/** Keeps a tooltip inside the frame of the map */
		tip?: Action<HTMLElement>;
	}

	let { model, unknown, chosen, onToggle, onShowAll, onAdoptLine, onEditLine, tip = () => {} }: Props = $props();

	// The alarm lines that have smoke detectors to show. The list does not follow the choice - choosing
	// one line must not take the others away - but it keeps a chosen line that has nothing to show.
	type Entry = {
		id: number;
		name: string;
		setting: string;
		color: string | undefined;
		registered: boolean;
		count: number;
		chosen: boolean;
	};
	const lines = $derived.by(() => {
		const counts = new Map<number, number>();
		for (const m of model.modules)
			if (m.lineId && (m.known || unknown)) counts.set(m.lineId, (counts.get(m.lineId) ?? 0) + 1);
		const all: Entry[] = [];
		for (const line of model.lines) {
			const count = counts.get(line.id) ?? 0;
			const isChosen = chosen.includes(line.id);
			if (!count && !isChosen) continue;
			all.push({
				id: line.id,
				// A line that is not registered is named with its line setting: the ID alone says little
				name: line.registered || !line.setting ? line.name : `${line.name} (${line.setting})`,
				setting: line.registered ? line.setting : '',
				color: isColor(line.color) ? line.color : undefined,
				registered: line.registered,
				count,
				chosen: isChosen
			});
		}
		// The gateway's own lines first, in the order of the page Alarm Lines; then the others, the one with
		// the most smoke detectors first
		return [
			...all.filter((l) => l.registered),
			...all.filter((l) => !l.registered).sort((a, b) => b.count - a.count)
		];
	});
	const any = $derived(chosen.length > 0);
</script>

{#snippet lineEntry(line: Entry)}
	<!-- Two buttons in one: the left one chooses the line, the right one edits or adopts it -->
	{@const action = line.registered ? !!onEditLine : !!onAdoptLine}
	<!-- A chosen line stands out by its light ground; the others have the ground of the frame and a quiet outline -->
	{@const ground = line.chosen ? 'bg-base-100' : 'hover:bg-base-100/60 bg-transparent'}
	<!-- A line that is not registered has a dashed outline, as a smoke detector that is not registered has -->
	{@const outline = line.registered ? 'border-base-content/20' : 'border-base-content/40 border-dashed'}
	<li
		class="inline-flex"
		data-testid="survey-line"
		data-line={line.id}
		data-registered={line.registered}
		data-chosen={line.chosen}
	>
		<div class={line.setting ? 'tooltip tooltip-top' : ''} use:tip data-tip={line.setting ? `Line setting ${line.setting}` : undefined}>
			<button
				type="button"
				class="btn btn-sm gap-1.5 px-2 font-normal shadow-none {action ? 'rounded-r-none' : ''} {ground} {outline}"
				aria-pressed={line.chosen}
				aria-label={`Show alarm line ${line.name}`}
				onclick={() => onToggle(line.id)}
			>
				<span
					class="bullet"
					style={line.color ? `background-color: ${line.color}` : 'border: 1.5px dashed currentColor'}
				></span>
				<span class="max-w-48 truncate">{line.name}</span>
				<span class="text-base-content/50 text-xs">{line.count}</span>
			</button>
		</div>
		{#if line.registered && onEditLine}
			<div class="tooltip tooltip-top" use:tip data-tip="Edit alarm line">
				<button
					type="button"
					class="btn btn-sm btn-square btn-primary -ml-px rounded-l-none shadow-none"
					aria-label={`Edit alarm line ${line.name}`}
					onclick={() => onEditLine(line.id)}><Edit class="h-5 w-5" /></button
				>
			</div>
		{:else if !line.registered && onAdoptLine}
			<div class="tooltip tooltip-top" use:tip data-tip="Adopt alarm line">
				<button
					type="button"
					class="btn btn-sm btn-square btn-primary -ml-px rounded-l-none shadow-none"
					aria-label={`Adopt alarm line ${line.name}`}
					onclick={() => onAdoptLine(line.id)}><Adopt class="h-5 w-5" /></button
				>
			</div>
		{/if}
	</li>
{/snippet}

{#if lines.length > 0}
	<!-- Below the drawing: the colours tell the smoke detectors apart, a click shows the chosen lines only -->
	<div class="border-base-content/10 flex items-start gap-2 border-t px-2 pt-3 pb-2" data-testid="survey-lines">
		<ul class="flex flex-1 flex-wrap items-center gap-1.5">
			{#each lines as line (line.id)}{@render lineEntry(line)}{/each}
		</ul>
		<div class="tooltip tooltip-left flex-none" data-tip="Show all">
			<button
				type="button"
				class="btn btn-sm btn-square bg-base-100 shadow-sm"
				aria-label="Show all"
				disabled={!any}
				onclick={onShowAll}
				data-testid="survey-lines-all"
			>
				<ShowAll class="h-4 w-4" />
			</button>
		</div>
	</div>
{/if}

<style>
	.bullet {
		flex: none;
		width: 0.75rem;
		height: 0.75rem;
		border-radius: 9999px;
		box-sizing: border-box;
	}
</style>
