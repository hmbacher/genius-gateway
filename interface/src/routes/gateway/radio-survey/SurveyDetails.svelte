<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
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
	import {
		buildIcons,
		currentPalette,
		ICON_LINE,
		WEAK_RING,
		type MapIcons,
		type MapPalette
	} from '$lib/genius/radioSurveyDrawing';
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

	// The symbols of the map, in the colours of the present design
	let palette = $state<MapPalette>();
	const icons = $derived<MapIcons | undefined>(palette ? buildIcons(palette) : undefined);
	let darkQuery: MediaQueryList | undefined;
	const readPalette = () => (palette = currentPalette(document.querySelector('.survey-ground')));
	onMount(() => {
		readPalette();
		darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
		darkQuery.addEventListener('change', readPalette);
	});
	onDestroy(() => darkQuery?.removeEventListener('change', readPalette));

	/** The two directions of the link to the gateway, each at the side that receives it */
	const towardsGateway = $derived(
		module && signal
			? `Gateway hears it at ${module.rssi} dBm (${signal.name}${module.rssiTime > 0 ? ', ' + seenText(module.rssiTime) : ''})`
			: 'Not heard by the gateway'
	);
	const fromGateway = $derived(
		module && back
			? `It hears the gateway at ${module.gwRssi} dBm (${back.name}${module.gwRssiTime > 0 ? ', ' + seenText(module.gwRssiTime) : ''})`
			: 'Not known how well it hears the gateway'
	);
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
				if (myReport !== null) misses.push({ name, note: '' });
				if (theirReport !== null) missedBy.push({ name, note: '' });
				if (link.both) both.push({ name, note: '' });
				else if (mine || theirs) {
					// the other direction is not known unless the two asked each other or one reported the other
					const open = !link.missing && !otherWayKnown(link);
					(mine ? hearsOnly : heardOnly).push({
						name,
						note: open ? 'other direction not known' : ''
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

{#snippet action(tip: string, style: string, onclick: () => void, icon: import('svelte').Snippet)}
	<div class="tooltip tooltip-left" data-tip={tip}>
		<button class="btn btn-square {style}" aria-label={tip} {onclick}>
			{@render icon()}
		</button>
	</div>
{/snippet}

{#if module}
	<div class="flex items-start gap-2">
		<h3 class="min-w-0 grow pt-1 font-semibold break-words">{module.name}</h3>
		{#if onClose}
			<!-- above the grip of the floating details, which spans their top -->
			<button
				class="btn btn-ghost btn-circle btn-sm relative z-10 -mr-1 shrink-0"
				aria-label="Close the details"
				onclick={onClose}
			>
				<Close class="h-5 w-5" />
			</button>
		{/if}
	</div>
	<div class="flex items-start gap-2">
		<div class="text-base-content/60 flex min-w-0 grow flex-wrap items-center gap-x-1.5 gap-y-1 pt-0.5">
			{#if module.known}<span class="basis-full">Radio module {module.sn}</span>{/if}
			{#if line}
				<span>{lineText(view.model, module)}</span>
			{:else}
				<span class="badge badge-sm badge-soft">alarm line not known</span>
			{/if}
			{#if !module.known}<span class="badge badge-sm badge-soft">not registered</span>{/if}
		</div>
		<!-- moved down to the top of the letters beside them -->
		<div class="relative z-10 mt-1.5 flex shrink-0 items-center gap-1.5" data-testid="survey-details-actions">
			{#if !module.known && onAddDevice}
				{#snippet addIcon()}<Add class="h-6 w-6" />{/snippet}
				{@render action('Add detector', 'btn-primary', () => onAddDevice(module.id), addIcon)}
			{/if}
			{#if module.known && onEditDevice}
				{#snippet editIcon()}<Edit class="h-6 w-6" />{/snippet}
				{@render action('Edit detector', 'btn-primary', () => onEditDevice(module.id), editIcon)}
			{/if}
			{#if newLine && onAddLine}
				{#snippet lineIcon()}<span class="relative inline-flex"
						><Ring class="h-6 w-6" /><Plus
							class="bg-primary absolute -right-1.5 -bottom-1 h-3.5 w-3.5 rounded-full"
						/></span
					>{/snippet}
				{@render action('Add alarm line', 'btn-primary', () => onAddLine(newLine.id), lineIcon)}
			{/if}
			{#if !module.known && onForget}
				{#snippet removeIcon()}<Remove class="h-6 w-6" />{/snippet}
				{@render action('Remove from the survey', 'btn-error', () => onForget(module.id), removeIcon)}
			{/if}
		</div>
	</div>
	{#snippet level(dbm: number | null, quality: { color: string } | null, tip: string, testid: string, end: boolean)}
		<span
			class="tooltip tooltip-bottom flex shrink-0 items-center font-medium whitespace-nowrap"
			class:tip-from-start={!end}
			class:tip-from-end={end}
			data-tip={tip}
			data-testid={testid}
		>
			{#if quality && dbm !== null}<span class="dot" style="background: {quality.color}"></span>{dbm} dBm
			{:else}<span class="text-base-content/40 block h-0.5 w-2.5 bg-current"></span>{/if}
		</span>
	{/snippet}
	<div class="mt-2 flex items-center gap-2" data-testid="survey-details-link">
		{#if icons}<img src={icons.gateway} alt="Genius Gateway" width="34" class="shrink-0" />{/if}
		{@render level(module.rssi, signal, towardsGateway, 'survey-details-gateway-hears', false)}
		<span class="text-base-content/40 flex min-w-6 grow items-center" aria-hidden="true">
			<svg width="7" height="10" viewBox="0 0 7 10" class="shrink-0"><path d="M7 0 L0 5 L7 10 Z" fill="currentColor" /></svg>
			<span class="grow {signal || back ? 'h-0.5 bg-current' : 'h-0 border-t-2 border-dashed border-current'}"></span>
			<svg width="7" height="10" viewBox="0 0 7 10" class="shrink-0"><path d="M0 0 L7 5 L0 10 Z" fill="currentColor" /></svg>
		</span>
		{@render level(module.gwRssi, back, fromGateway, 'survey-details-it-hears', true)}
		{#if icons && palette}
			<span class="relative flex shrink-0">
				{#if module.known}
					<img class="disc" src={icons.detector} alt="Detector" style="border: {ICON_LINE}px solid {palette.node}" />
				{:else}
					<img class="disc" src={icons.unknown} alt="Unknown detector" style="border: {ICON_LINE}px solid transparent" />
					<svg class="dashes" width="26" height="26" aria-hidden="true"
						><circle
							cx="13"
							cy="13"
							r={13 - ICON_LINE / 2}
							fill="none"
							stroke={palette.unknownRing}
							stroke-width={ICON_LINE}
							stroke-dasharray="4 3"
						/></svg
					>
				{/if}
			</span>
		{/if}
	</div>
	{#if stateText(module)}
		<div><span class="dot bg-error"></span>{stateText(module)}</div>
	{/if}
	{#if view.flagged[module.id]}
		<div class="mt-1">
			<span class="dot" style="background: {WEAK_RING}"></span>Weak spot: {view.flagged[module.id]}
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
						{#if item.note}<span class="text-base-content/60">({item.note})</span>{/if}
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
	/* The tips of the two values open towards the middle of the link. Centred under a value they reached past
	   the edge of the details, which then scrolled sideways - even while the tips were hidden. */
	.tip-from-start::before {
		left: 0;
		transform: translateY(var(--tt-pos, -0.25rem));
		max-width: 16rem;
	}
	.tip-from-end::before {
		left: auto;
		right: 0;
		transform: translateY(var(--tt-pos, -0.25rem));
		max-width: 16rem;
	}
	/* Not "ring": that is a class of the style library */
	img.disc {
		width: 26px;
		height: 26px;
		padding: 4px;
		border-radius: 50%;
		box-sizing: border-box;
	}
	svg.dashes {
		position: absolute;
		top: 0;
		left: 0;
	}
</style>
