<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import { gatewayLink, passesAlarms, rssiClass, type SurveyView } from '$lib/genius/radioSurvey';
	import { isColor } from '$lib/genius/lineColors';
	import Adopt from '~icons/tabler/shield-check';
	import Edit from '~icons/tabler/pencil';
	import {
		ALARM_RING,
		buildIcons,
		currentPalette,
		FAULT_RING,
		ICON_LINE,
		WEAK_RING,
		type MapIcons,
		type MapPalette
	} from '$lib/genius/radioSurveyDrawing';

	interface Props {
		/** What the map shows: the legend names its signs only */
		view: SurveyView;
		/** Adopt an alarm line that is not registered (not offered without it) */
		onAdoptLine?: (lineId: number) => void;
		/** Edit a registered alarm line (not offered without it) */
		onEditLine?: (lineId: number) => void;
	}

	let { view, onAdoptLine, onEditLine }: Props = $props();

	// The alarm lines of the smoke detectors on screen: the colour of a line is the colour of its
	// smoke detectors on the map. Registered lines first, as the gateway lists them.
	type LegendLine = { id: number; name: string; color: string | undefined; registered: boolean; count: number };
	const lines = $derived.by(() => {
		const counts = new Map<number, number>();
		for (const m of view.modules) if (m.lineId) counts.set(m.lineId, (counts.get(m.lineId) ?? 0) + 1);
		const all: LegendLine[] = [];
		for (const line of view.model.lines) {
			const count = counts.get(line.id);
			if (!count) continue;
			all.push({
				id: line.id,
				// A line that is not registered is named with its line setting: the ID alone says little
				name: line.registered || !line.setting ? line.name : `${line.name} (${line.setting})`,
				color: isColor(line.color) ? line.color : undefined,
				registered: line.registered,
				count
			});
		}
		return { registered: all.filter((l) => l.registered), others: all.filter((l) => !l.registered) };
	});

	const GOOD = rssiClass(-60);
	const FAIR = rssiClass(-75);
	const WEAK = rssiClass(-90);

	const shown = $derived.by(() => {
		const modules = view.modules;
		const signals = new Set<string>();
		for (const m of modules) {
			const value = gatewayLink(m);
			if (value !== null && m.rssi !== null) signals.add(rssiClass(value).name);
		}
		return {
			registered: modules.some((m) => m.known),
			unknown: modules.some((m) => !m.known),
			alarm: modules.some((m) => m.alarm),
			fault: modules.some((m) => !m.alarm && m.faults.length > 0),
			weakSpot: Object.keys(view.flagged).length > 0,
			signals,
			linked: view.links.some(passesAlarms),
			missing: view.links.some((l) => l.missing)
		};
	});

	let root = $state<HTMLDivElement>();
	let palette = $state<MapPalette>();
	const icons = $derived<MapIcons | undefined>(palette ? buildIcons(palette) : undefined);

	let darkQuery: MediaQueryList | undefined;
	const readPalette = () => (palette = currentPalette(root?.closest('.survey-ground')));

	onMount(() => {
		readPalette();
		darkQuery = window.matchMedia('(prefers-color-scheme: dark)');
		darkQuery.addEventListener('change', readPalette);
	});
	onDestroy(() => darkQuery?.removeEventListener('change', readPalette));
</script>

{#snippet lineEntry(line: LegendLine)}
	<li class="line" data-testid="legend-line" data-line={line.id} data-registered={line.registered}>
		<span
			class="bullet"
			style={line.color ? `background-color: ${line.color}` : `border: 1.5px dashed ${palette?.unknownRing ?? 'currentColor'}`}
		></span>
		<span class="min-w-0 break-words">{line.name}</span>
		<span class="text-base-content/50 text-xs">{line.count}</span>
		{#if line.registered && onEditLine}
			<button
				type="button"
				class="btn btn-ghost btn-xs btn-circle"
				aria-label={`Edit alarm line ${line.name}`}
				onclick={() => onEditLine(line.id)}><Edit class="h-4 w-4" /></button
			>
		{:else if !line.registered && onAdoptLine}
			<button
				type="button"
				class="btn btn-ghost btn-xs"
				aria-label={`Adopt alarm line ${line.name}`}
				onclick={() => onAdoptLine(line.id)}><Adopt class="h-4 w-4" />Adopt</button
			>
		{/if}
	</li>
{/snippet}

<!-- A label is a few words: what needs a sentence is behind its info icon -->
<div class="legend-box">
	{#if lines.registered.length + lines.others.length > 0}
		<!-- The alarm lines come first: their colours are what tells the smoke detectors apart -->
		<div class="lines" data-testid="legend-lines">
			{#if lines.registered.length}
				<div>
					<div class="heading">Alarm lines</div>
					<ul>
						{#each lines.registered as line (line.id)}{@render lineEntry(line)}{/each}
					</ul>
				</div>
			{/if}
			{#if lines.others.length}
				<div>
					<div class="heading">
						Not registered
						<InfoPopover class="align-middle" label="About alarm lines that are not registered" placement="top-start">
							<p>
								Alarm lines the gateway heard that are not its own - a neighbour's, for example. If one of
								them is yours, adopt it.
							</p>
						</InfoPopover>
					</div>
					<ul>
						{#each lines.others as line (line.id)}{@render lineEntry(line)}{/each}
					</ul>
				</div>
			{/if}
		</div>
	{/if}
	<div bind:this={root} class="legend">
		{#if palette && icons}
			<span class="sym"><img src={icons.gateway} alt="" width="38" /></span><span>Genius Gateway</span>

			{#if shown.registered}
				<span class="sym"
					><img
						class="disc"
						src={icons.plain}
						alt=""
						style="border: {ICON_LINE}px solid {palette.text2}"
					/></span
				><span>Registered detector</span>
			{/if}

			{#if shown.unknown}
				<!-- The dashed ring is drawn: as a border of this size the dashes run into a line -->
				<span class="sym"
					><img class="disc" src={icons.plain} alt="" style="border: {ICON_LINE}px solid transparent" /><svg
						class="dashes"
						width="26"
						height="26"
						><circle
							cx="13"
							cy="13"
							r={13 - ICON_LINE / 2}
							fill="none"
							stroke={palette.text2}
							stroke-width={ICON_LINE}
							stroke-dasharray="4 3"
						/></svg
					></span
				><span
					>Unknown detector
					<InfoPopover class="align-middle" label="About unknown detectors" placement="top-start">
						<p>A radio module in range that is not registered - a neighbour's, for example.</p>
					</InfoPopover></span
				>
			{/if}

			{#if shown.alarm}
				<span class="sym"
					><img
						class="disc"
						src={icons.alarm}
						alt=""
						style="border: {ALARM_RING}px solid {palette.red}; background: {palette.alarmFill}"
					/><img class="sign" src={icons.flame} alt="" /></span
				><span>Detector in alarm</span>
			{/if}

			{#if shown.fault}
				<span class="sym"
					><img
						class="disc"
						src={icons.plain}
						alt=""
						style="border: {FAULT_RING}px solid {palette.red}"
					/><img class="sign" src={icons.fault} alt="" /></span
				><span>Detector with a fault</span>
			{/if}

			{#if shown.weakSpot}
				<span class="sym"
					><img
						class="disc"
						src={icons.plain}
						alt=""
						style="border: {ICON_LINE}px solid {palette.text2}; box-shadow: 0 0 0 3px {WEAK_RING}"
					/><img class="sign left" src={icons.weak} alt="" /></span
				><span
					>Weak spot
					<InfoPopover class="align-middle" label="About weak spots" placement="top-start">
						<p>
							Without it the alarm line falls apart, its alarm does not reach the line or the gateway,
							or it got no answer in the last line test.
						</p>
					</InfoPopover></span
				>
			{/if}

			{#if shown.signals.has(GOOD.name)}
				<svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke={GOOD.color} stroke-width={GOOD.width} /></svg
				><span
					><span class="tooltip tooltip-top cursor-help" data-tip="The gateway hears the detector at -70 dBm or better"
						>Good connection</span
					></span
				>
			{/if}
			{#if shown.signals.has(FAIR.name)}
				<svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke={FAIR.color} stroke-width={FAIR.width} /></svg
				><span
					><span class="tooltip tooltip-top cursor-help" data-tip="The gateway hears the detector at -70 to -80 dBm"
						>Fair connection</span
					></span
				>
			{/if}
			{#if shown.signals.has(WEAK.name)}
				<svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke={WEAK.color} stroke-width={WEAK.width} /></svg
				><span
					><span class="tooltip tooltip-top cursor-help" data-tip="The gateway hears the detector below -80 dBm"
						>Weak connection</span
					></span
				>
			{/if}
			{#if shown.linked}
				<svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke={palette.link} stroke-width="1.5" /></svg
				><span>Radio link</span>
			{/if}
			{#if shown.missing}
				<svg width="40" height="14"
					><line
						x1="2"
						y1="7"
						x2="38"
						y2="7"
						stroke={palette.red}
						stroke-width="2"
						stroke-dasharray="5 4"
					/><rect x="14" y="1" width="12" height="12" fill={palette.surface} /><path
						d="M16.5 3.5 L23.5 10.5 M23.5 3.5 L16.5 10.5"
						stroke={palette.red}
						stroke-width="2"
						stroke-linecap="round"
					/></svg
				><span
					>Reported missing
					<InfoPopover class="align-middle" label="About links reported missing" placement="top-start">
						<p>A detector reported that it does not hear the other one any more.</p>
					</InfoPopover></span
				>
			{/if}
		{/if}
	</div>
</div>

<style>
	/* The columns follow the width of the legend, not of the window: the menu takes a part of it */
	.legend-box {
		container-type: inline-size;
	}
	.legend {
		display: grid;
		grid-template-columns: 44px 1fr;
		gap: 8px 8px;
		align-items: center;
	}
	@container (min-width: 600px) {
		.legend {
			grid-template-columns: repeat(2, 44px 1fr);
		}
	}
	@container (min-width: 820px) {
		.legend {
			grid-template-columns: repeat(3, 44px 1fr);
		}
	}
	.lines {
		display: flex;
		flex-wrap: wrap;
		gap: 0.75rem 2.5rem;
		margin-bottom: 0.9rem;
		padding-bottom: 0.9rem;
		border-bottom: 1px solid color-mix(in oklab, currentColor 10%, transparent);
	}
	.lines .heading {
		display: flex;
		align-items: center;
		gap: 0.25rem;
		min-height: 1.5rem;
		margin-bottom: 0.1rem;
		font-size: 0.75rem;
		font-weight: 600;
		opacity: 0.6;
	}
	.lines ul {
		display: flex;
		flex-wrap: wrap;
		gap: 0.25rem 1.25rem;
	}
	.line {
		display: flex;
		align-items: center;
		gap: 0.4rem;
		min-height: 1.75rem;
	}
	.bullet {
		flex: none;
		width: 0.75rem;
		height: 0.75rem;
		border-radius: 9999px;
		box-sizing: border-box;
	}
	.legend > span:not(.sym) {
		padding-right: 1rem;
	}
	.legend svg {
		display: block;
		justify-self: center;
	}
	.sym {
		position: relative;
		display: flex;
		justify-content: center;
	}
	/* Not "ring": that is a class of the style library, and it draws a dark line around the symbol */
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
		left: 50%;
		transform: translateX(-50%);
	}
	img.sign {
		position: absolute;
		top: -7px;
		right: -2px;
		width: 18px;
		height: 18px;
	}
	img.sign.left {
		right: auto;
		left: -2px;
	}
</style>
