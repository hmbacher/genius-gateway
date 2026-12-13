<script lang="ts">
	import { slide } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import {
		lineOf,
		lineText,
		otherWayKnown,
		rssiClass,
		seenText,
		stateText,
		type SurveyView
	} from '$lib/genius/radioSurvey';
	import { WEAK_RING } from '$lib/genius/radioSurveyDrawing';
	import Add from '~icons/tabler/circle-plus';
	import Edit from '~icons/tabler/pencil';
	import Remove from '~icons/tabler/trash';
	import Ring from '~icons/tabler/topology-ring-2';
	import Plus from '~icons/tabler/plus';
	import Close from '~icons/tabler/x';
	import Down from '~icons/tabler/chevron-down';

	interface Props {
		view: SurveyView;
		selected: string | null;
		/** Forget an unknown detector (admin action) */
		onForget?: (id: string) => void;
		/** Add an unknown detector to the gateway */
		onAddDevice?: (id: string) => void;
		/** Edit a registered detector */
		onEditDevice?: (id: string) => void;
		/** Add the alarm line of a detector to the gateway */
		onAddLine?: (lineId: number) => void;
		onClose?: () => void;
	}

	let { view, selected, onForget, onAddDevice, onEditDevice, onAddLine, onClose }: Props = $props();

	const module = $derived(selected ? view.byId[selected] : undefined);
	const signal = $derived(module && module.rssi !== null ? rssiClass(module.rssi) : null);
	const back = $derived(module && module.gwRssi !== null ? rssiClass(module.gwRssi) : null);
	const line = $derived(module ? lineOf(view.model, module) : undefined);
	/** Its alarm line is known, but not one of the gateway */
	const newLine = $derived(module && module.lineId !== 0 && line && !line.registered ? line : undefined);

	type Item = { name: string; note: string };

	/** The links of the selected detector, by direction */
	const groups = $derived.by(() => {
		const both: Item[] = [];
		const hearsOnly: Item[] = [];
		const heardOnly: Item[] = [];
		const misses: Item[] = [];
		const missedBy: Item[] = [];
		if (module) {
			for (const link of view.all) {
				if (link.a !== module.id && link.b !== module.id) continue;
				const isA = link.a === module.id;
				const name = view.byId[isA ? link.b : link.a].name;
				const mine = isA ? link.ab : link.ba;
				const theirs = isA ? link.ba : link.ab;
				const myReport = isA ? link.abMissing : link.baMissing;
				const theirReport = isA ? link.baMissing : link.abMissing;
				if (myReport !== null) misses.push({ name, note: seenText(myReport) });
				if (theirReport !== null) missedBy.push({ name, note: seenText(theirReport) });
				if (link.both) both.push({ name, note: seenText(link.seen) });
				else if (mine || theirs) {
					// the other direction is not known unless the two asked each other or one reported the other
					const open = !link.missing && !otherWayKnown(link);
					(mine ? hearsOnly : heardOnly).push({
						name,
						note: seenText(link.seen) + (open ? ', other direction not known' : '')
					});
				}
			}
		}
		const byName = (p: Item, q: Item) => p.name.localeCompare(q.name);
		return [
			{ title: 'Hear each other', items: both.sort(byName), always: true },
			{ title: 'Hears only', items: hearsOnly.sort(byName), always: true },
			{ title: 'Is heard only by', items: heardOnly.sort(byName), always: true },
			{ title: 'Reported as missing', items: misses.sort(byName), always: false },
			{ title: 'Reported missing by', items: missedBy.sort(byName), always: false }
		].filter((group) => group.always || group.items.length);
	});

	/** Folded sections, by title; they stay folded from one detector to the next */
	let folded = $state<Record<string, boolean>>({});
	const unfolded = (title: string, count: number) => count > 0 && !folded[title];
</script>

{#snippet action(tip: string, onclick: () => void, icon: import('svelte').Snippet)}
	<div class="tooltip tooltip-bottom" data-tip={tip}>
		<button class="btn btn-ghost btn-circle btn-sm" aria-label={tip} {onclick}>
			{@render icon()}
		</button>
	</div>
{/snippet}

{#if module}
	<div class="flex items-start gap-2">
		<h3 class="min-w-0 grow pt-1 font-semibold break-words">{module.name}</h3>
		<!-- above the grip of the floating details, which spans their top -->
		<div class="relative z-10 -mr-1 flex shrink-0 items-center" data-testid="survey-details-actions">
			{#if !module.known && onAddDevice}
				{#snippet addIcon()}<Add class="h-5 w-5" />{/snippet}
				{@render action('Add detector', () => onAddDevice(module.id), addIcon)}
			{/if}
			{#if module.known && onEditDevice}
				{#snippet editIcon()}<Edit class="h-5 w-5" />{/snippet}
				{@render action('Edit detector', () => onEditDevice(module.id), editIcon)}
			{/if}
			{#if newLine && onAddLine}
				{#snippet lineIcon()}<span class="relative inline-flex"
						><Ring class="h-5 w-5" /><Plus
							class="bg-base-100 absolute -right-1.5 -bottom-1 h-3 w-3 rounded-full"
						/></span
					>{/snippet}
				{@render action('Add alarm line', () => onAddLine(newLine.id), lineIcon)}
			{/if}
			{#if !module.known && onForget}
				{#snippet removeIcon()}<Remove class="h-5 w-5" />{/snippet}
				{@render action('Remove from the survey', () => onForget(module.id), removeIcon)}
			{/if}
			{#if onClose}
				<button class="btn btn-ghost btn-circle btn-sm" aria-label="Close the details" onclick={onClose}>
					<Close class="h-5 w-5" />
				</button>
			{/if}
		</div>
	</div>
	<div class="text-base-content/60 flex flex-wrap items-center gap-x-1.5 gap-y-1">
		{#if module.known}<span>Radio module {module.sn}</span>{/if}
		{#if line}
			{#if module.known}<span>·</span>{/if}<span>{lineText(view.model, module)}</span>
		{:else}
			<span class="badge badge-sm badge-soft">alarm line not known</span>
		{/if}
		{#if !module.known}<span class="badge badge-sm badge-soft">not registered</span>{/if}
	</div>
	<div class="mt-1">
		{#if signal}
			<span class="dot" style="background: {signal.color}"></span>Gateway hears it at {module.rssi} dBm
			({signal.name}{module.rssiTime > 0 ? ', ' + seenText(module.rssiTime) : ''})
		{:else}
			Not heard by the gateway
		{/if}
	</div>
	{#if back}
		<div data-testid="survey-details-back">
			<span class="dot" style="background: {back.color}"></span>It hears the gateway at {module.gwRssi} dBm
			({back.name}{module.gwRssiTime > 0 ? ', ' + seenText(module.gwRssiTime) : ''})
		</div>
	{/if}
	{#if stateText(module)}
		<div><span class="dot bg-error"></span>{stateText(module)}</div>
	{/if}
	{#if view.flagged[module.id]}
		<div class="mt-1">
			<span class="dot" style="background: {WEAK_RING}"></span>Weak spot: {view.flagged[module.id]}
		</div>
	{/if}
	{#if module.asked > 0 && !view.flagged[module.id]?.startsWith('Asked ')}
		<div class="text-base-content/60 mt-1">
			Asked {module.asked === 1 ? 'once' : `${module.asked} times`} who hears it in the last line test
		</div>
	{/if}
	{#each groups as group (group.title)}
		{@const open = unfolded(group.title, group.items.length)}
		<button
			class="text-base-content/60 enabled:hover:text-base-content mt-2 flex w-full items-center gap-1 py-1 text-start text-xs font-semibold tracking-wide uppercase disabled:cursor-default"
			disabled={group.items.length === 0}
			aria-expanded={open}
			data-testid="survey-details-section"
			onclick={() => (folded[group.title] = !folded[group.title])}
		>
			<span class="grow">{group.title} ({group.items.length})</span>
			<Down
				class="h-4 w-4 shrink-0 transition-transform duration-300 ease-in-out {open ? 'rotate-180' : ''} {group
					.items.length === 0
					? 'opacity-30'
					: ''}"
			/>
		</button>
		{#if open}
			<ul class="list-disc pl-4" transition:slide|local={{ duration: 300, easing: cubicOut }}>
				{#each group.items as item (item.name)}
					<li>
						{item.name}
						<span class="text-base-content/60">({item.note})</span>
					</li>
				{/each}
			</ul>
		{/if}
	{/each}
{/if}

<style>
	.dot {
		display: inline-block;
		width: 9px;
		height: 9px;
		border-radius: 50%;
		margin-right: 5px;
	}
</style>
