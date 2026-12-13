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

<!-- The labels are kept to a word or two: what needs a sentence is behind an info icon -->
<div bind:this={root} class="frame">
<div class="legend">
	{#if palette && icons}
		<h4>Devices</h4>
		<div class="entries">
			<span class="entry"><span class="sym"><img src={icons.gateway} alt="" width="38" /></span>Gateway</span>

			<span class="entry"
				><span class="sym"
					><img
						class="ring"
						src={icons.detector}
						alt=""
						style="border: {ICON_LINE}px solid {palette.node}"
					/></span
				>Registered</span
			>

			<span class="entry"
				><span class="sym"
					><img
						class="ring"
						src={icons.unknown}
						alt=""
						style="border: {ICON_LINE}px dashed {palette.unknownRing}"
					/></span
				>Unknown
				<InfoPopover label="About unknown smoke detectors" placement="top-start">
					<p>A radio module in range that is not registered - a neighbour's, for example.</p>
				</InfoPopover></span
			>

			<span class="entry"
				><span class="sym"
					><img
						class="ring"
						src={icons.alarm}
						alt=""
						style="border: {ALARM_RING}px solid {palette.red}; background: {palette.alarmFill}"
					/><img class="sign" src={icons.flame} alt="" /></span
				>Alarm</span
			>

			<span class="entry"
				><span class="sym"
					><img
						class="ring"
						src={icons.detector}
						alt=""
						style="border: {FAULT_RING}px solid {palette.red}"
					/><img class="sign" src={icons.fault} alt="" /></span
				>Fault</span
			>

			{#if marks}
				<span class="entry"
					><span class="sym"
						><img
							class="ring"
							src={icons.detector}
							alt=""
							style="border: {ICON_LINE}px solid {palette.node}; box-shadow: 0 0 0 3px {WEAK_RING}"
						/><img class="sign left" src={icons.weak} alt="" /></span
					>Weak spot
					<InfoPopover label="About weak spots" placement="top-start">
						<p>
							Without it the alarm line falls apart, its alarm does not reach the line or the
							gateway, or it got no answer in the last line test.
						</p>
					</InfoPopover></span
				>
			{/if}
		</div>

		<h4>
			Gateway links
			<InfoPopover label="About the links to the gateway" placement="top-start">
				<p>
					Good: -70 dBm or better. Fair: down to -80 dBm. Weak: below that. The number on the line
					is the signal strength in dBm.
				</p>
			</InfoPopover>
		</h4>
		<div class="entries">
			<span class="entry"
				><svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke="#0aac23" stroke-width="4" /></svg
				>Good</span
			>
			<span class="entry"
				><svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke="#e0a100" stroke-width="3" /></svg
				>Fair</span
			>
			<span class="entry"
				><svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke="#dc3c3d" stroke-width="2" /></svg
				>Weak</span
			>
		</div>

		<h4>Detector links</h4>
		<div class="entries">
			<span class="entry"
				><svg width="40" height="14"
					><line x1="2" y1="7" x2="38" y2="7" stroke={palette.link} stroke-width="1.5" /></svg
				>Both directions</span
			>
			<span class="entry"
				><svg width="40" height="14"
					><line
						x1="2"
						y1="7"
						x2="30"
						y2="7"
						stroke={palette.link}
						stroke-width="1.5"
						stroke-dasharray="5 4"
					/><path d="M30 3 L38 7 L30 11 Z" fill={palette.link} /></svg
				>One direction
				<InfoPopover label="About links in one direction" placement="top-start">
					<p>
						The smoke detector at the start of the arrow is heard by the one at its tip. Select one
						of them to see whether the other direction is missing or not known yet.
					</p>
				</InfoPopover></span
			>
			<span class="entry"
				><svg width="40" height="14"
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
				>Reported missing
				<InfoPopover label="About links reported missing" placement="top-start">
					<p>A smoke detector reported that it does not hear the other one any more.</p>
				</InfoPopover></span
			>
		</div>
	{/if}
</div>
</div>

<style>
	/* A group a row: its name, then its entries side by side. With little room the name is above. */
	.frame {
		container-type: inline-size;
	}
	.legend {
		display: grid;
		grid-template-columns: 1fr;
		gap: 2px 20px;
		align-items: center;
	}
	@container (min-width: 520px) {
		.legend {
			grid-template-columns: max-content 1fr;
			row-gap: 6px;
		}
	}
	h4 {
		display: flex;
		align-items: center;
		gap: 2px;
		min-height: 32px;
		font-size: 0.75rem;
		font-weight: 600;
		letter-spacing: 0.025em;
		text-transform: uppercase;
		color: color-mix(in oklab, var(--color-base-content) 60%, transparent);
	}
	/* The text of an info icon is not part of the heading */
	h4 :global([role='dialog']) {
		letter-spacing: normal;
		text-transform: none;
	}
	.entries {
		display: flex;
		flex-wrap: wrap;
		gap: 2px 22px;
	}
	.entry {
		display: inline-flex;
		align-items: center;
		gap: 6px;
		min-height: 32px;
		white-space: nowrap;
	}
	.entry svg {
		display: block;
		flex: none;
	}
	.sym {
		position: relative;
		display: flex;
		flex: none;
		justify-content: center;
		min-width: 30px;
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
