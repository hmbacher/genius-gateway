<script lang="ts">
	import { onDestroy, onMount, tick, untrack } from 'svelte';
	import { goto } from '$app/navigation';
	import { modals } from 'svelte-modals';
	import { user } from '$lib/stores/user';
	import { socket } from '$lib/stores/socket';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import { notifications } from '$lib/components/toasts/notifications';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import InfoDialog from '$lib/components/InfoDialog.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import Collapsible from '$lib/components/Collapsible.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import SpinnerSmall from '$lib/components/SpinnerSmall.svelte';
	import type { AlarmLine, ConfigCheckProbeEvent, GeniusDevices } from '$lib/types/models';
	import { jsonDateReviver } from '$lib/utils/misc';
	import { escapeHtml } from '$lib/genius/entityRename';
	import { lineMismatchWarningHtml, resolveLineSetting } from '$lib/genius/line';
	import {
		buildModel,
		buildView,
		GATEWAY_NODE,
		GATEWAY_SN,
		seenText,
		statsText,
		type RadioSurveyData,
		type RadioSurveyEvent,
		type RadioSurveyRunState,
		type SurveyFilter
	} from '$lib/genius/radioSurvey';
	import {
		manualPlace,
		placeDetails,
		type MapHighlight,
		type Placement
	} from '$lib/genius/radioSurveyPlacement';
	import { authHeaders, fetchAlarmLines } from '../smoke-detectors/restApi';
	import RadioMap from './RadioMap.svelte';
	import RadioMatrix from './RadioMatrix.svelte';
	import SurveyDetails from './SurveyDetails.svelte';
	import SurveyLegend from './SurveyLegend.svelte';
	import SurveyIcon from '~icons/tabler/chart-dots-3';
	import Radar from '~icons/tabler/radar';
	import LineTest from '~icons/tabler/location';
	import Stop from '~icons/tabler/player-stop';
	import Clear from '~icons/tabler/trash';
	import Fit from '~icons/tabler/arrows-maximize';
	import Rings from '~icons/tabler/restore';
	import Cancel from '~icons/tabler/x';
	import Check from '~icons/tabler/check';
	import IconSettings from '~icons/tabler/adjustments';
	import IconLegend from '~icons/tabler/list-details';

	$effect(() => {
		if (!$user.admin) goto('/');
	});

	let survey = $state<RadioSurveyData | null>(null);
	let alarmLines = $state<AlarmLine[]>([]);
	let loadFailed = $state(false);

	let filter = $state<SurveyFilter>({ line: 'all', unknown: false, links: true, mark: true });
	let mode = $state<'map' | 'matrix'>('map');
	let selected = $state<string | null>(null);
	let fitRequest = $state(0);
	let settingsOpen = $state(false);

	// The details of the selected smoke detector float on the map, where they cover least of it
	let highlight = $state<MapHighlight | null>(null);
	let detailsElement = $state<HTMLElement>();
	let place = $state<Placement | null>(null);
	let placeMoves = $state(false);
	/** Where the user moved the details, and for which smoke detector */
	let manual: { x: number; y: number; id: string } | null = null;
	let dragging = $state<{ dx: number; dy: number } | null>(null);

	function dragStart(event: PointerEvent) {
		if (!place || !detailsElement) return;
		(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
		dragging = { dx: event.clientX - place.x, dy: event.clientY - place.y };
		event.preventDefault();
	}

	function dragMove(event: PointerEvent) {
		if (!dragging || !detailsElement || !highlight || !selected) return;
		const size = { width: detailsElement.offsetWidth, height: detailsElement.offsetHeight };
		const at = { x: event.clientX - dragging.dx, y: event.clientY - dragging.dy };
		place = manualPlace(highlight, size, at);
		manual = { x: place.x, y: place.y, id: selected };
	}

	$effect(() => {
		if (!selected) manual = null; // closed: the next smoke detector is placed anew
	});

	$effect(() => {
		const shapes = highlight;
		const element = detailsElement;
		// Below the map (narrow screen) and below a matrix they are not placed
		if (!element || !shapes || !selected || mode !== 'map' || getComputedStyle(element).position !== 'absolute') {
			place = null;
			placeMoves = false;
			return;
		}
		const size = { width: element.offsetWidth, height: element.offsetHeight };
		const id = selected;
		untrack(() => {
			let next: Placement | null = null;
			if (manual) {
				// Where the user put them they stay - unless that covers part of another selection
				next = manualPlace(shapes, size, manual);
				if (manual.id !== id && next.cost > 0) next = manual = null;
				else manual.id = id;
			}
			next ??= placeDetails(shapes, size, place?.key);
			if (!place || place.key !== next.key || place.x !== next.x || place.y !== next.y) place = next;
			// The first place is taken at once; from then on the details glide to a better one
			if (!placeMoves) requestAnimationFrame(() => (placeMoves = !!place));
		});
	});

	let run = $state<RadioSurveyRunState>({ active: false });
	let stopping = $state(false);
	let probing = $state(false);

	const model = $derived(survey ? buildModel(survey, geniusDevices.devices, alarmLines) : null);
	const view = $derived(model ? buildView(model, filter) : null);
	const unknownCount = $derived(model ? model.modules.filter((m) => !m.known).length : 0);
	const busy = $derived(run.active || probing);

	/** The alarm line a line test would be started for: the one chosen, or the only one there is */
	const testLine = $derived.by(() => {
		if (!model) return null;
		const registered = model.lines.filter((l) => l.registered);
		if (filter.line !== 'all') return registered.find((l) => l.id === filter.line) ?? null;
		return registered.length === 1 ? registered[0] : null;
	});
	const runLine = $derived(model?.lines.find((l) => l.id === run.lineId));
	const shownLine = $derived(
		model && filter.line !== 'all' ? model.lines.find((l) => l.id === filter.line) : undefined
	);
	/** Alarm lines on screen whose smoke detectors were never seen probing each other */
	const notSurveyed = $derived(
		model
			? model.lines.filter(
					(l) =>
						l.registered &&
						!l.surveyed &&
						(filter.line === 'all' || filter.line === l.id) &&
						model.modules.filter((m) => m.lineId === l.id).length > 1
				)
			: []
	);

	$effect(() => {
		if (selected && view && !view.byId[selected]) selected = null;
	});
	$effect(() => {
		if (model && filter.line !== 'all' && !model.lines.some((l) => l.id === filter.line))
			filter.line = 'all';
	});

	// ── Reading ────────────────────────────────────────────────────────────────

	async function fetchSurvey() {
		try {
			const response = await fetch('/rest/radio-survey', { method: 'GET', headers: authHeaders() });
			if (response.status !== 200) throw new Error(String(response.status));
			const data = (await response.json()) as RadioSurveyData;
			survey = data;
			run = data.run?.active ? data.run : { active: false };
			if (!run.active) stopping = false;
			loadFailed = false;
		} catch (error) {
			console.error('Failed to read the radio survey:', error);
			if (!survey) loadFailed = true;
		}
	}

	async function fetchLines() {
		const lines = await fetchAlarmLines();
		if (lines) alarmLines = lines.lines;
	}

	async function refreshDevices() {
		try {
			const response = await fetch('/rest/gateway-devices', { method: 'GET', headers: authHeaders() });
			if (response.status === 200) {
				geniusDevices.devices = (
					JSON.parse(await response.text(), jsonDateReviver) as GeniusDevices
				).devices;
			}
		} catch (error) {
			console.error('Failed to refresh the smoke detectors:', error);
		}
	}

	async function post(path: string, body?: unknown): Promise<{ ok: boolean; reason?: string }> {
		try {
			const response = await fetch(path, {
				method: 'POST',
				headers: authHeaders(),
				body: body === undefined ? undefined : JSON.stringify(body)
			});
			if (response.ok) return { ok: true };
			const answer = await response.json().catch(() => ({}));
			return { ok: false, reason: answer?.reason };
		} catch {
			return { ok: false };
		}
	}

	// ── Signal Probe ───────────────────────────────────────────────────────────

	let probeTimer: ReturnType<typeof setTimeout> | undefined;

	async function startProbe() {
		if (busy) return;
		probing = true;
		const result = await post('/rest/config-check-probe');
		if (!result.ok) {
			probing = false;
			notifications.error(result.reason ?? 'Could not start the Signal Probe.', 5000);
			return;
		}
		// Should the event that ends it be missed
		clearTimeout(probeTimer);
		probeTimer = setTimeout(() => (probing = false), 75000);
	}

	function onProbeEvent(event: ConfigCheckProbeEvent) {
		if (event.phase === 'started') probing = true;
		else if (event.phase === 'cancelled') probing = false;
		else if (event.phase === 'done') {
			probing = false;
			clearTimeout(probeTimer);
			const count = event.responderCount ?? 0;
			notifications.success(
				`Signal Probe done: ${count} smoke detector${count === 1 ? '' : 's'} answered.`,
				5000
			);
			refreshDevices();
			fetchSurvey();
		}
	}

	// ── Line test ──────────────────────────────────────────────────────────────

	function confirmLineTest() {
		const line = testLine;
		if (!line || busy) return;
		const alarmLine = alarmLines.find((l) => l.id >>> 0 === line.id);
		modals.open(ConfirmDialog, {
			title: 'Confirm line test',
			message:
				`Start a line test of the alarm line "${escapeHtml(line.name)}"?<br />` +
				'Its smoke detectors signal the test, audibly, until the gateway ends it after about ' +
				'90 seconds.' +
				(alarmLine ? lineMismatchWarningHtml(resolveLineSetting(alarmLine, geniusDevices.devices)) : ''),
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Start', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				const result = await post('/rest/radio-survey/run', { lineId: line.id });
				if (!result.ok) {
					notifications.error(result.reason ?? 'Could not start the line test.', 5000);
					return;
				}
				stopping = false;
				run = { active: true, lineId: line.id, elapsedMs: 0, durationMs: 90000, modules: 0, links: 0 };
			}
		});
	}

	async function stopLineTest() {
		if (!run.active || stopping) return;
		stopping = true;
		const result = await post('/rest/radio-survey/run/stop');
		if (!result.ok) {
			stopping = false;
			notifications.error(result.reason ?? 'Could not end the line test.', 5000);
		}
	}

	function onSurveyEvent(event: RadioSurveyEvent) {
		if (event.phase === 'running') {
			run = { active: true, ...event };
		} else if (event.phase === 'done') {
			run = { active: false };
			stopping = false;
			fetchSurvey();
			const modules = event.modules ?? 0;
			const links = event.links ?? 0;
			notifications.success(
				`Line test done: ${modules} smoke detector${modules === 1 ? '' : 's'} heard, ` +
					`${links} time${links === 1 ? '' : 's'} one heard another.`,
				6000
			);
			if (event.stopSent === false) {
				modals.open(InfoDialog, {
					title: 'Line test not ended',
					message:
						'The gateway could not end the line test. The smoke detectors end it by themselves ' +
						'after about 15 minutes; "Stop line test" on the page Alarm Lines ends it earlier.',
					variant: 'warning',
					onDismiss: () => modals.close()
				});
			}
		} else if (event.phase === 'changed') {
			fetchSurvey();
		}
	}

	// While a line test runs the map fills in
	$effect(() => {
		if (!run.active) return;
		const timer = setInterval(fetchSurvey, 5000);
		return () => clearInterval(timer);
	});

	// ── Arrangement ────────────────────────────────────────────────────────────

	/** A smoke detector was moved: every place on screen that is new or changed is stored. */
	async function onMoved(places: Record<string, { x: number; y: number }>) {
		if (!survey || !model) return;
		const changed = Object.entries(places)
			.filter(([id, place]) => {
				const stored = model.places[id];
				return !stored || stored.x !== place.x || stored.y !== place.y;
			})
			.map(([id, place]) => ({ sn: id === GATEWAY_NODE ? GATEWAY_SN : Number(id), ...place }));
		if (!changed.length) return;

		const kept = survey.positions.filter((p) => !changed.some((c) => c.sn === p.sn >>> 0));
		survey.positions = [...kept, ...changed];
		for (let i = 0; i < changed.length; i += 40) {
			const result = await post('/rest/radio-survey/positions', { positions: changed.slice(i, i + 40) });
			if (!result.ok) {
				notifications.error(result.reason ?? 'The arrangement could not be stored.', 5000);
				return;
			}
		}
	}

	async function setLocked(locked: boolean) {
		if (!survey) return;
		survey.locked = locked;
		const result = await post('/rest/radio-survey/positions', { locked });
		if (!result.ok) notifications.error(result.reason ?? 'The setting could not be stored.', 5000);
	}

	function confirmBackToRings() {
		modals.open(ConfirmDialog, {
			title: 'Back to the rings',
			message: 'Put every smoke detector back to its place in the rings? The places set by hand are lost.',
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				const result = await post('/rest/radio-survey/positions', { reset: true });
				if (!result.ok) {
					notifications.error(result.reason ?? 'The arrangement could not be reset.', 5000);
					return;
				}
				if (survey) survey.positions = [];
				await tick();
				fitRequest++;
			}
		});
	}

	function confirmClear() {
		modals.open(ConfirmDialog, {
			title: 'Clear the radio survey',
			message:
				'Forget which smoke detectors hear each other and how well the gateway hears them? ' +
				'The arrangement of the map stays.',
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Yes', icon: Check }
			},
			onConfirm: async () => {
				modals.close();
				const result = await post('/rest/radio-survey/clear');
				if (!result.ok) {
					notifications.error(result.reason ?? 'The radio survey could not be cleared.', 5000);
					return;
				}
				await fetchSurvey();
			}
		});
	}

	async function forget(id: string) {
		const result = await post('/rest/radio-survey/forget', { sn: Number(id) });
		if (!result.ok) {
			notifications.error(result.reason ?? 'The smoke detector could not be removed.', 5000);
			return;
		}
		selected = null;
		await fetchSurvey();
	}

	onMount(() => {
		fetchSurvey();
		fetchLines();
		socket.on<RadioSurveyEvent>('radio-survey', onSurveyEvent);
		socket.on<ConfigCheckProbeEvent>('config-check-probe', onProbeEvent);
	});

	onDestroy(() => {
		socket.off('radio-survey', onSurveyEvent);
		socket.off('config-check-probe', onProbeEvent);
		clearTimeout(probeTimer);
	});

	const remainingS = $derived(
		Math.max(0, Math.ceil(((run.durationMs ?? 0) - (run.elapsedMs ?? 0)) / 1000))
	);
</script>

{#if $user.admin}
	<div class="mx-0 my-1 flex flex-col space-y-4 sm:mx-8 sm:my-8">
		<SettingsCard collapsible={false} maxwidth="max-w-7xl" overflowX="visible" overflowY="visible">
			{#snippet icon()}
				<SurveyIcon class="h-6 w-6" />
			{/snippet}
			{#snippet title()}
				<span class="flex items-center gap-2">
					Radio Survey
					<InfoPopover label="About the radio survey">
						<p>
							The map shows how well the gateway hears each smoke detector and which smoke detectors
							hear each other.
						</p>
						<p class="mt-2">
							<strong>Signal Probe</strong> is silent. It measures how well the gateway hears the smoke
							detectors in its range.
						</p>
						<p class="mt-2">
							<strong>Line test</strong> starts a line test of one alarm line and ends it after about 90
							seconds. Its smoke detectors signal the test, audibly. It shows which smoke detectors of
							the line hear each other.
						</p>
						<p class="mt-2">
							The map also grows by itself: a smoke detector that passes a packet on hears its sender,
							and smoke detectors with radio link supervision report the ones they miss.
						</p>
						<p class="mt-2">
							Select a smoke detector to see what it hears. Drag it to place it: the arrangement is stored
							in the gateway.
						</p>
					</InfoPopover>
				</span>
			{/snippet}
			{#snippet actions()}
				<div class="tooltip tooltip-bottom" data-tip="Start a Signal Probe">
					<button
						class="btn btn-primary btn-md"
						aria-label="Start a Signal Probe"
						disabled={!survey || busy}
						onclick={startProbe}
					>
						{#if probing}<SpinnerSmall />{:else}<Radar class="h-6 w-6" />{/if}
					</button>
				</div>
				<div
					class="tooltip tooltip-left"
					data-tip={testLine ? `Start a line test of "${testLine.name}"` : 'Line test: choose an alarm line in the settings first'}
				>
					<button
						class="btn btn-primary btn-md"
						aria-label="Start a line test"
						disabled={!survey || busy || !testLine}
						onclick={confirmLineTest}
					>
						{#if run.active}<SpinnerSmall />{:else}<LineTest class="h-6 w-6" />{/if}
					</button>
				</div>
				<div class="tooltip tooltip-left" data-tip="Clear the radio survey">
					<button
						class="btn btn-primary btn-md"
						aria-label="Clear the radio survey"
						disabled={!survey || busy || survey.modules.length === 0}
						onclick={confirmClear}
					>
						<Clear class="h-6 w-6" />
					</button>
				</div>
			{/snippet}

			{#if loadFailed}
				<div class="divider my-0"></div>
				<p class="text-error p-4 text-sm">The radio survey could not be read from the gateway.</p>
			{:else if !survey || !model || !view}
				<Spinner />
			{:else}
				<div class="survey-ground bg-base-200 flex flex-col gap-3 p-4 text-sm">
					{#if run.active}
						<div class="alert alert-info alert-soft flex flex-wrap items-center gap-3" data-testid="survey-run">
							<SpinnerSmall />
							<span class="grow">
								Line test of "{runLine?.name ?? run.lineId}" -
								{#if stopping || remainingS === 0}
									ending the test
								{:else}
									listening, {remainingS} s left
								{/if}
								· {run.modules ?? 0} smoke detector{run.modules === 1 ? '' : 's'} heard, {run.links ?? 0}
								time{run.links === 1 ? '' : 's'} one heard another
							</span>
							<button class="btn btn-sm" disabled={stopping || remainingS === 0} onclick={stopLineTest}>
								<Stop class="h-4 w-4" /> End now
							</button>
						</div>
					{:else if probing}
						<div class="alert alert-info alert-soft flex items-center gap-3" data-testid="survey-probe">
							<SpinnerSmall />
							<span>Signal Probe is running - this takes about a minute.</span>
						</div>
					{/if}

					<div data-testid="survey-settings">
						<Collapsible bind:open={settingsOpen} class="max-w-none! overflow-visible! shadow-lg">
							{#snippet icon()}
								<IconSettings class="h-6 w-6" />
							{/snippet}
							{#snippet title()}
								<span class="flex flex-wrap items-baseline gap-x-3">
									<span>Settings</span>
									{#if !settingsOpen}
										<span class="text-base-content/60 text-sm font-normal" data-testid="survey-settings-summary">
											{mode === 'map' ? 'Map' : 'Matrix'} · {shownLine ? shownLine.name : 'All alarm lines'}
										</span>
									{/if}
								</span>
							{/snippet}
							<div class="grid w-full grid-cols-1 content-center gap-x-4 gap-y-2 px-4 text-base sm:grid-cols-2">
								<div>
									<div class="flex items-center gap-1">
										<label class="label" for="surveyView">View</label>
										<InfoPopover label="About the view">
											<p>Map: the smoke detectors and their links as a network. Matrix: the same as a table.</p>
										</InfoPopover>
									</div>
									<select class="select select-bordered w-full pl-3" id="surveyView" bind:value={mode} aria-label="View">
										<option value="map">Map</option>
										<option value="matrix">Matrix</option>
									</select>
								</div>
								<div>
									<div class="flex items-center gap-1">
										<label class="label" for="surveyLine">Alarm line</label>
										<InfoPopover label="About the alarm line">
											<p>Shows the smoke detectors of one alarm line only. A line test runs on the alarm line chosen here.</p>
										</InfoPopover>
									</div>
									<select
										class="select select-bordered w-full pl-3"
										id="surveyLine"
										bind:value={filter.line}
										aria-label="Alarm line"
									>
										<option value="all">All alarm lines</option>
										{#each model.lines as line (line.id)}
											<option value={line.id}>{line.name}{line.setting ? ` (${line.setting})` : ''}</option>
										{/each}
									</select>
								</div>
							</div>
							<div class="mt-2 grid w-full grid-cols-1 content-center gap-x-4 gap-y-2 px-4 text-base sm:grid-cols-2">
								<!-- The info icon follows the text and stays out of the label: a click on it is not a click on the switch -->
								<div class="flex items-center gap-2">
									<input id="surveyUnknown" type="checkbox" class="toggle toggle-primary shrink-0" bind:checked={filter.unknown} />
									<span>
										<label class="label inline cursor-pointer whitespace-normal" for="surveyUnknown">Show unknown smoke detectors{unknownCount ? ` (${unknownCount})` : ''}</label>
										<InfoPopover class="align-middle" label="About unknown smoke detectors">
											<p>
												Radio modules in range that are not registered - a neighbour's, for example. Select one to
												remove it from the survey.
											</p>
										</InfoPopover>
									</span>
								</div>
								<div class="flex items-center gap-2">
									<input id="surveyLinks" type="checkbox" class="toggle toggle-primary shrink-0" bind:checked={filter.links} />
									<span>
										<label class="label inline cursor-pointer whitespace-normal" for="surveyLinks">Show links between smoke detectors</label>
										<InfoPopover class="align-middle" label="About the links between smoke detectors">
											<p>
												Off: only the links to the gateway are drawn.
											</p>
										</InfoPopover>
									</span>
								</div>
								<div class="flex items-center gap-2">
									<input id="surveyMark" type="checkbox" class="toggle toggle-primary shrink-0" bind:checked={filter.mark} />
									<span>
										<label class="label inline cursor-pointer whitespace-normal" for="surveyMark">Mark weak spots</label>
										<InfoPopover class="align-middle" label="About marking weak spots">
											<p>
												Marks where an alarm has no second radio path. Only alarm lines with a line test are judged.
											</p>
										</InfoPopover>
									</span>
								</div>
								{#if mode === 'map'}
									<div class="flex items-center gap-2">
										<input
											id="surveyLock"
											type="checkbox"
											class="toggle toggle-primary shrink-0"
											checked={survey.locked}
											onchange={(event) => setLocked(event.currentTarget.checked)}
										/>
										<span>
											<label class="label inline cursor-pointer whitespace-normal" for="surveyLock">Lock the arrangement</label>
											<InfoPopover class="align-middle" label="About locking the arrangement">
												<p>
													The smoke detectors can no longer be dragged on the map by mistake.
												</p>
											</InfoPopover>
										</span>
									</div>
								{/if}
							</div>
						</Collapsible>
					</div>

					{#if shownLine?.lastRun}
						<div class="text-base-content/60 text-xs" data-testid="survey-last-run">
							Last line test of "{shownLine.name}": {seenText(shownLine.lastRun.time)} ·
							{shownLine.lastRun.modules} smoke detector{shownLine.lastRun.modules === 1 ? '' : 's'}
							heard
						</div>
					{/if}
					{#if notSurveyed.length}
						<div class="text-base-content/60 text-xs" data-testid="survey-not-surveyed">
							No line test yet for {notSurveyed.map((l) => `"${l.name}"`).join(', ')}: which of
							{notSurveyed.length === 1 ? 'its' : 'their'} smoke detectors hear each other is not known.
						</div>
					{/if}
					{#if survey.full}
						<div class="text-warning text-xs">
							The radio survey is full: not everything that was heard is kept.
						</div>
					{/if}

					<div class="border-base-content/15 rounded-box relative overflow-hidden border">
							<div class="stage bg-base-200 relative" data-testid="survey-stage">
								{#if view.modules.length === 0}
									<p class="text-base-content/60 p-6">
										No smoke detectors to show. Register smoke detectors, or run a Signal Probe to find
										the ones in range.
									</p>
								{:else if mode === 'map'}
									<div class="absolute top-2 left-2 z-10 flex gap-1">
										<div class="tooltip tooltip-right" data-tip="Fit the map into the window">
											<button class="btn btn-sm btn-square bg-base-100 shadow-sm" aria-label="Fit" onclick={() => fitRequest++}>
												<Fit class="h-4 w-4" />
											</button>
										</div>
										<div class="tooltip tooltip-right" data-tip="Back to the rings">
											<button
												class="btn btn-sm btn-square bg-base-100 shadow-sm"
												aria-label="Back to the rings"
												disabled={survey.positions.length === 0}
												onclick={confirmBackToRings}
											>
												<Rings class="h-4 w-4" />
											</button>
										</div>
									</div>
									<RadioMap
										{view}
										{selected}
										locked={survey.locked}
										{fitRequest}
										onSelect={(id) => (selected = id)}
										{onMoved}
										onHighlight={(shapes) => (highlight = shapes)}
									/>
								{:else}
									<RadioMatrix {view} {selected} onSelect={(id) => (selected = id)} />
								{/if}
							</div>
							<div class="border-base-content/15 text-base-content/60 border-t px-3 py-2 text-xs" data-testid="survey-stats">
								{statsText(view)}
								{#if model.withoutModule}
									· {model.withoutModule} smoke detector{model.withoutModule === 1 ? '' : 's'} without a
									radio module not shown
								{/if}
							</div>
						{#if selected && view.byId[selected]}
							<!-- On the map the details float in its corner; below a matrix or on a narrow screen they follow it -->
							<aside
								bind:this={detailsElement}
								class="details border-base-content/15 relative border-t p-3 {mode === 'map' ? 'floating' : ''}"
								class:moves={placeMoves && !dragging}
								style={place ? `left: ${place.x}px; top: ${place.y}px; right: auto` : undefined}
								data-testid="survey-details"
								data-place={place?.key}
							>
								<div
									class="grip"
									role="presentation"
									title="Drag to move"
									data-testid="survey-details-grip"
									onpointerdown={dragStart}
									onpointermove={dragMove}
									onpointerup={() => (dragging = null)}
									onpointercancel={() => (dragging = null)}
								>
									<span></span>
								</div>
								<button
									class="btn btn-ghost btn-xs btn-circle absolute top-2 right-2"
									aria-label="Close the details"
									onclick={() => (selected = null)}
								>
									<Cancel class="h-4 w-4" />
								</button>
								<SurveyDetails {view} {selected} onForget={forget} />
							</aside>
						{/if}
					</div>

					<div data-testid="survey-legend">
						<Collapsible open={true} class="max-w-none! overflow-visible! shadow-lg">
							{#snippet icon()}
								<IconLegend class="h-6 w-6" />
							{/snippet}
							{#snippet title()}
								<span>Legend</span>
							{/snippet}
							<div class="px-4"><SurveyLegend marks={filter.mark} /></div>
						</Collapsible>
					</div>
				</div>
			{/if}
		</SettingsCard>
	</div>
{/if}

<style>
	.stage {
		height: max(520px, calc(100vh - 24rem));
	}
	/* The handle the floating details are moved by: across their top, left of the close button */
	.grip {
		display: none;
		position: absolute;
		top: 0;
		left: 0;
		right: 2.25rem;
		height: 2rem;
		justify-content: center;
		cursor: move;
		touch-action: none;
		user-select: none;
	}
	.grip span {
		width: 2.25rem;
		height: 4px;
		margin-top: 4px;
		margin-left: 2.25rem;
		border-radius: 2px;
		background: color-mix(in oklab, var(--color-base-content) 25%, transparent);
	}
	.grip:hover span {
		background: color-mix(in oklab, var(--color-base-content) 50%, transparent);
	}
	@media (min-width: 1024px) {
		.details.floating {
			position: absolute;
			top: 0.5rem;
			right: 0.5rem;
			z-index: 10;
			width: 19rem;
			max-height: calc(100% - 3.5rem);
			overflow-y: auto;
			border: 1px solid color-mix(in oklab, var(--color-base-content) 15%, transparent);
			border-radius: var(--radius-box);
			background: var(--color-base-100);
			box-shadow: 0 6px 18px rgb(0 0 0 / 0.18);
		}
		.details.floating .grip {
			display: flex;
		}
		.details.floating.moves {
			transition:
				left 0.25s ease,
				top 0.25s ease;
		}
	}
</style>
