<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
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
		/** The weak spots are marked on the map */
		marks: boolean;
	}

	let { marks }: Props = $props();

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

<!-- A label is a few words: what needs a sentence is behind its info icon -->
<div class="legend-box">
	<div bind:this={root} class="legend">
		{#if palette && icons}
			<span class="sym"><img src={icons.gateway} alt="" width="38" /></span><span>Genius Gateway</span>

			<span class="sym"
				><img
					class="disc"
					src={icons.detector}
					alt=""
					style="border: {ICON_LINE}px solid {palette.node}"
				/></span
			><span>Registered smoke detector</span>

			<!-- The dashed ring is drawn: as a border of this size the dashes run into a line -->
			<span class="sym"
				><img class="disc" src={icons.unknown} alt="" style="border: {ICON_LINE}px solid transparent" /><svg
					class="dashes"
					width="26"
					height="26"
					><circle
						cx="13"
						cy="13"
						r={13 - ICON_LINE / 2}
						fill="none"
						stroke={palette.unknownRing}
						stroke-width={ICON_LINE}
						stroke-dasharray="4 3"
					/></svg
				></span
			><span
				>Unknown smoke detector
				<InfoPopover class="align-middle" label="About unknown smoke detectors" placement="top-start">
					<p>A radio module in range that is not registered - a neighbour's, for example.</p>
				</InfoPopover></span
			>

			<span class="sym"
				><img
					class="disc"
					src={icons.alarm}
					alt=""
					style="border: {ALARM_RING}px solid {palette.red}; background: {palette.alarmFill}"
				/><img class="sign" src={icons.flame} alt="" /></span
			><span>Smoke detector in alarm</span>

			<span class="sym"
				><img
					class="disc"
					src={icons.detector}
					alt=""
					style="border: {FAULT_RING}px solid {palette.red}"
				/><img class="sign" src={icons.fault} alt="" /></span
			><span>Smoke detector with a fault</span>

			{#if marks}
				<span class="sym"
					><img
						class="disc"
						src={icons.detector}
						alt=""
						style="border: {ICON_LINE}px solid {palette.node}; box-shadow: 0 0 0 3px {WEAK_RING}"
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

			<svg width="40" height="14"><line x1="2" y1="7" x2="38" y2="7" stroke="#0aac23" stroke-width="4" /></svg
			><span
				><span class="tooltip tooltip-top cursor-help" data-tip="The gateway hears the smoke detector at -70 dBm or better"
					>Good connection</span
				></span
			>
			<svg width="40" height="14"><line x1="2" y1="7" x2="38" y2="7" stroke="#e0a100" stroke-width="3" /></svg
			><span
				><span class="tooltip tooltip-top cursor-help" data-tip="The gateway hears the smoke detector at -70 to -80 dBm"
					>Fair connection</span
				></span
			>
			<svg width="40" height="14"><line x1="2" y1="7" x2="38" y2="7" stroke="#dc3c3d" stroke-width="2" /></svg
			><span
				><span class="tooltip tooltip-top cursor-help" data-tip="The gateway hears the smoke detector below -80 dBm"
					>Weak connection</span
				></span
			>
			<svg width="40" height="14"
				><line x1="2" y1="7" x2="38" y2="7" stroke={palette.link} stroke-width="1.5" /></svg
			><span>Hear each other</span>
			<svg width="40" height="14"
				><line
					x1="2"
					y1="7"
					x2="30"
					y2="7"
					stroke={palette.link}
					stroke-width="1.5"
					stroke-dasharray="5 4"
				/><path d="M30 3 L38 7 L30 11 Z" fill={palette.link} /></svg
			><span>Heard in this direction only</span>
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
					<p>A smoke detector reported that it does not hear the other one any more.</p>
				</InfoPopover></span
			>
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
