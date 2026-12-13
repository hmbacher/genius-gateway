<script lang="ts">
	import { onDestroy, onMount } from 'svelte';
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

<div bind:this={root} class="legend">
	{#if palette && icons}
		<span class="sym"><img src={icons.gateway} alt="" width="38" /></span><span>Gateway</span>

		<span class="sym"
			><img
				class="ring"
				src={icons.detector}
				alt=""
				style="border: {ICON_LINE}px solid {palette.node}"
			/></span
		><span>Registered smoke detector</span>

		<span class="sym"
			><img
				class="ring"
				src={icons.unknown}
				alt=""
				style="border: {ICON_LINE}px dashed {palette.unknownRing}"
			/></span
		><span>Unknown smoke detector (not registered)</span>

		<span class="sym"
			><img
				class="ring"
				src={icons.alarm}
				alt=""
				style="border: {ALARM_RING}px solid {palette.red}; background: {palette.alarmFill}"
			/><img class="sign" src={icons.flame} alt="" /></span
		><span>Smoke detector in alarm</span>

		<span class="sym"
			><img
				class="ring"
				src={icons.detector}
				alt=""
				style="border: {FAULT_RING}px solid {palette.red}"
			/><img class="sign" src={icons.fault} alt="" /></span
		><span>Smoke detector with a fault</span>

		{#if marks}
			<span class="sym"
				><img
					class="ring"
					src={icons.detector}
					alt=""
					style="border: {ICON_LINE}px solid {palette.node}; box-shadow: 0 0 0 3px {WEAK_RING}"
				/><img class="sign left" src={icons.weak} alt="" /></span
			><span
				>Weak spot: without it the alarm line falls apart, its alarm does not reach the line or the
				gateway, or it got no answer in the last line test</span
			>
		{/if}

		<svg width="40" height="14"><line x1="2" y1="7" x2="38" y2="7" stroke="#0aac23" stroke-width="4" /></svg
		><span>Gateway hears it well (-70 dBm or better)</span>
		<svg width="40" height="14"><line x1="2" y1="7" x2="38" y2="7" stroke="#e0a100" stroke-width="3" /></svg
		><span>Fair (-70 to -80 dBm)</span>
		<svg width="40" height="14"><line x1="2" y1="7" x2="38" y2="7" stroke="#dc3c3d" stroke-width="2" /></svg
		><span>Weak (below -80 dBm)</span>
		<svg width="40" height="14"
			><line x1="2" y1="7" x2="38" y2="7" stroke={palette.link} stroke-width="1.5" /></svg
		><span>Two smoke detectors hear each other</span>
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
		><span>Reported missing: a smoke detector does not hear the other one any more</span>
	{/if}
</div>

<style>
	.legend {
		display: grid;
		grid-template-columns: 44px 1fr;
		gap: 8px 8px;
		align-items: center;
	}
	/* Below the map there is room for the entries side by side */
	@media (min-width: 640px) {
		.legend {
			grid-template-columns: repeat(2, 44px 1fr);
		}
	}
	@media (min-width: 1100px) {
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
	img.ring {
		width: 26px;
		height: 26px;
		padding: 4px;
		border-radius: 50%;
		box-sizing: border-box;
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
