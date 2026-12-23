<script lang="ts">
	import { onDestroy, onMount, tick, untrack } from 'svelte';
	import { goto, replaceState } from '$app/navigation';
	import { page } from '$app/state';
	import { modals } from 'svelte-modals';
	import { user } from '$lib/stores/user';
	import { socket } from '$lib/stores/socket';
	import { geniusDevices } from '$lib/stores/geniusDevices.svelte';
	import { cc1101Status } from '$lib/stores/cc1101.svelte';
	import { notifications } from '$lib/components/toasts/notifications';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import InfoDialog from '$lib/components/InfoDialog.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import Collapsible from '$lib/components/Collapsible.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import type { AlarmLine, GeniusDevices } from '$lib/types/models';
	import { jsonDateReviver } from '$lib/utils/misc';
	import {
		buildModel,
		buildView,
		discoveryOver,
		discoveryRunning,
		GATEWAY_NODE,
		GATEWAY_SN,
		type Discovery,
		type RadioSurveyData,
		type RadioSurveyEvent,
		type SurveyFilter
	} from '$lib/genius/radioSurvey';
	import type { DiscoveryContext } from '$lib/genius/discovery';
	import {
		manualPlace,
		placeDetails,
		type MapHighlight,
		type Placement
	} from '$lib/genius/radioSurveyPlacement';
	import { clampSurveyHeight, loadSurveySettings, saveSurveySettings } from '$lib/genius/radioSurveySettings';
	import { authHeaders, fetchAlarmLines, postAlarmLines } from '../smoke-detectors/restApi';
	import EditAlarmLine from '../alarm-lines/EditAlarmLine.svelte';
	import EditIcon from '~icons/tabler/pencil';
	import { openAddAlarmLine, openAddFoundDevice } from '../smoke-detectors/addFound';
	import { openDeviceEditor } from '../smoke-detectors/deviceSave.svelte';
	import RadioMap from './RadioMap.svelte';
	import RadioMatrix from './RadioMatrix.svelte';
	import SurveyDetails from './SurveyDetails.svelte';
	import SurveyLegend from './SurveyLegend.svelte';
	import SurveyLines from './SurveyLines.svelte';
	import DiscoveryBar from './DiscoveryBar.svelte';
	import DiscoveryStartDialog from './DiscoveryStartDialog.svelte';
	import DiscoveryChoiceDialog from './DiscoveryChoiceDialog.svelte';
	import DiscoveryResultDialog from './DiscoveryResultDialog.svelte';
	import SurveyIcon from '~icons/tabler/chart-dots-3';
	import Radar from '~icons/tabler/radar';
	import Clear from '~icons/tabler/trash';
	import Fit from '~icons/tabler/arrows-maximize';
	import Rings from '~icons/tabler/restore';
	import Matrix from '~icons/tabler/table';
	import Unknown from '~icons/tabler/circle-dashed';
	import Links from '~icons/tabler/line';
	import WeakSpots from '~icons/tabler/alert-triangle';
	import Locked from '~icons/tabler/lock';
	import Unlocked from '~icons/tabler/lock-open';
	import Cancel from '~icons/tabler/x';
	import Check from '~icons/tabler/check';
	import IconLegend from '~icons/tabler/list-details';
	import Eye from '~icons/tabler/eye';

	$effect(() => {
		if (!$user.admin) goto('/');
	});

	let survey = $state<RadioSurveyData | null>(null);
	let alarmLines = $state<AlarmLine[]>([]);
	let loadFailed = $state(false);

	// The view, the alarm lines, the filters and the height of the drawing open the way this user left
	// them in this browser
	const keptSettings = loadSurveySettings($user.username);
	let filter = $state<SurveyFilter>(keptSettings.filter);
	let mode = $state<'map' | 'matrix'>(keptSettings.mode);
	/** The height the user gave the drawing; null: the height the page gives it */
	let areaHeight = $state<number | null>(keptSettings.height);
	/** The survey and the alarm lines were asked for: only then an alarm line that is not there is gone */
	let loaded = $state(false);

	/** Keep what the user just chose. What the page changes by itself is not kept. */
	function remember() {
		saveSurveySettings($user.username, { mode, filter, height: areaHeight });
	}

	// The grip in the middle of the drawing's lower edge is dragged to change its height - the height
	// only, the width is the card's
	const HEIGHT_STEP = 20;
	let sizing: { y: number; height: number } | null = null;
	function sizeStart(event: PointerEvent) {
		if (!mapArea || event.button !== 0) return;
		sizing = { y: event.clientY, height: mapArea.offsetHeight };
		(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
		event.preventDefault();
	}
	function sizeMove(event: PointerEvent) {
		if (sizing) areaHeight = clampSurveyHeight(sizing.height + event.clientY - sizing.y);
	}
	function sizeEnd() {
		if (!sizing) return;
		sizing = null;
		remember();
	}
	function sizeReset() {
		areaHeight = null;
		remember();
	}
	function sizeKey(event: KeyboardEvent) {
		if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
		if (!mapArea) return;
		event.preventDefault();
		areaHeight = clampSurveyHeight(mapArea.offsetHeight + (event.key === 'ArrowDown' ? HEIGHT_STEP : -HEIGHT_STEP));
		remember();
	}
	let selected = $state<string | null>(null);
	let fitRequest = $state(0);
	/** The drawing below the row of buttons: the details are placed on it */
	let mapArea = $state<HTMLElement>();
	/** How far the drawing is below the top of the frame the details float in */
	let mapTop = $state(0);
	/** How high the drawing is: the details stay on it, the alarm lines below it are not covered */
	let mapHeight = $state(0);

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
		mapTop = mapArea?.offsetTop ?? 0;
		mapHeight = mapArea?.offsetHeight ?? 0;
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

	// The guided discovery: its state as the gateway last sent it, and when
	let discovery = $state<Discovery>({ id: 0, step: 'idle' });
	let discoveryAt = $state(Date.now());
	/** A request about the discovery is under way */
	let requesting = $state(false);

	const model = $derived(survey ? buildModel(survey, geniusDevices.devices, alarmLines) : null);
	// The buttons of the map do not change the matrix: it has every link and marks every weak spot
	const view = $derived(
		model ? buildView(model, mode === 'matrix' ? { ...filter, links: true, mark: true } : filter) : null
	);
	const unknownCount = $derived(model ? model.modules.filter((m) => !m.known).length : 0);
	/** An alarm line is shown: no line is chosen, or it is one of the chosen */
	const lineShown = (lineId: number) => filter.lines.length === 0 || filter.lines.includes(lineId);
	/** Unknown smoke detectors of the chosen alarm lines that the filter hides */
	const hiddenUnknown = $derived(
		model && !filter.unknown ? model.modules.filter((m) => !m.known && lineShown(m.lineId)).length : 0
	);

	/** A click on an alarm line below the drawing: it joins the chosen lines, or leaves them */
	function toggleLine(lineId: number) {
		filter.lines = filter.lines.includes(lineId)
			? filter.lines.filter((id) => id !== lineId)
			: [...filter.lines, lineId];
		remember();
	}

	function showAllLines() {
		filter.lines = [];
		remember();
	}
	const busy = $derived(discoveryRunning(discovery));
	/** The map is drawn: it has buttons of its own and a legend */
	const onMap = $derived(mode === 'map' && !!view && view.modules.length > 0);

	/** Half the width of the longest tooltip of the buttons above the map */
	const TIP_ROOM = 120;
	/** A tooltip of a button near a side of the map opens away from it: the frame cuts off what is outside */
	function tipInside(node: HTMLElement) {
		const place = () => {
			const stage = node.closest('.stage')?.getBoundingClientRect();
			if (!stage) return;
			const box = node.getBoundingClientRect();
			const middle = box.left + box.width / 2;
			const fromStart = middle - stage.left < TIP_ROOM;
			node.classList.toggle('tip-from-start', fromStart);
			node.classList.toggle('tip-from-end', !fromStart && stage.right - middle < TIP_ROOM);
		};
		node.addEventListener('pointerenter', place);
		node.addEventListener('focusin', place);
		return {
			destroy() {
				node.removeEventListener('pointerenter', place);
				node.removeEventListener('focusin', place);
			}
		};
	}

	/** A separator of the buttons above the map goes with the button before it, so it never starts a row. Where
	 * the button after it wrapped, it would end one: it is not shown there */
	function separators(node: HTMLElement) {
		const middle = (el: Element | null | undefined) => {
			const box = el?.getBoundingClientRect();
			return box ? box.top + box.height / 2 : NaN;
		};
		const update = () => {
			for (const line of node.querySelectorAll<HTMLElement>('[data-separator]')) {
				const oneRow = Math.abs(middle(line) - middle(line.parentElement?.nextElementSibling)) < 4;
				// hidden, not removed: the buttons stay where they are
				line.style.visibility = oneRow ? '' : 'hidden';
			}
		};
		// a button that grows (the alarm line chosen) moves the next one without changing the size of the whole
		const resized = new ResizeObserver(update);
		const watch = () => {
			resized.disconnect();
			resized.observe(node);
			for (const child of node.children) resized.observe(child);
		};
		const changed = new MutationObserver(watch);
		changed.observe(node, { childList: true });
		watch();
		return {
			destroy() {
				resized.disconnect();
				changed.disconnect();
			}
		};
	}

	/** Alarm lines on screen whose smoke detectors were never seen probing each other */
	const notSurveyed = $derived(
		model
			? model.lines.filter(
					(l) =>
						l.registered &&
						!l.surveyed &&
						lineShown(l.id) &&
						model.modules.filter((m) => m.lineId === l.id).length > 1
				)
			: []
	);

	$effect(() => {
		if (selected && view && !view.byId[selected]) selected = null;
	});
	$effect(() => {
		// A chosen alarm line that is gone would hide everything, with no button to end it
		if (loaded && model && filter.lines.some((id) => !model.lines.some((l) => l.id === id)))
			filter.lines = filter.lines.filter((id) => model.lines.some((l) => l.id === id));
	});

	// ── Reading ────────────────────────────────────────────────────────────────

	async function fetchSurvey() {
		try {
			const response = await fetch('/rest/radio-survey', { method: 'GET', headers: authHeaders() });
			if (response.status !== 200) throw new Error(String(response.status));
			const data = (await response.json()) as RadioSurveyData;
			survey = data;
			if (data.discovery) applyDiscovery(data.discovery);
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

	/** POST to the gateway; the reason it gave if it refused */
	async function post(
		path: string,
		body?: unknown
	): Promise<{ ok: boolean; reason?: string; answer?: Record<string, unknown> }> {
		try {
			const response = await fetch(path, {
				method: 'POST',
				headers: authHeaders(),
				body: body === undefined ? undefined : JSON.stringify(body)
			});
			const answer = await response.json().catch(() => ({}));
			if (response.ok) return { ok: true, answer };
			return { ok: false, reason: answer?.reason };
		} catch {
			return { ok: false };
		}
	}

	// ── Discovery ──────────────────────────────────────────────────────────────
	// The gateway runs it: a Signal Probe, the choice of the alarm lines, their line tests. The
	// page shows its progress above the map, asks for the choice, and shows the result.

	const DISCOVERY = '/rest/radio-survey/discovery';
	const CHOICE_DIALOG = 'discovery-choice';
	const RESULT_DIALOG = 'discovery-result';
	/** The discovery whose choice / result this page opened by itself already */
	let choiceShownFor = -1;
	let resultShownFor = -1;
	/** The last discovery seen running on this page: only its result opens by itself */
	let seenRunning = -1;

	/** Read live by the dialogs */
	const context: DiscoveryContext = {
		get discovery() {
			return discovery;
		},
		get receivedAt() {
			return discoveryAt;
		},
		get alarmLines() {
			return alarmLines;
		},
		get devices() {
			return geniusDevices.devices;
		},
		get model() {
			return model;
		},
		get radioOff() {
			return cc1101Status.off;
		}
	};

	function applyDiscovery(next: Discovery) {
		const wasRunning = discoveryRunning(discovery) && discovery.id === next.id;
		discovery = next;
		discoveryAt = Date.now();
		if (discoveryRunning(next)) seenRunning = next.id;

		if (next.step === 'choose' && choiceShownFor !== next.id) {
			choiceShownFor = next.id;
			openChoice();
		} else if (next.step !== 'choose') {
			modals.closeById(CHOICE_DIALOG);
		}
		if (discoveryOver(next) && (wasRunning || seenRunning === next.id) && resultShownFor !== next.id) {
			resultShownFor = next.id;
			refreshDevices(); // the Signal Probe stored how well the gateway hears the smoke detectors
			openResult();
		}
	}

	function openStart() {
		if (busy) return;
		modals.open(DiscoveryStartDialog, {
			radioOff: cc1101Status.off,
			alarming: geniusDevices.devices.some((d) => d.isAlarming),
			noLines: !alarmLines.some((line) => line.registered),
			onStart: async () => {
				const result = await post(DISCOVERY, {});
				if (!result.ok) return result.reason ?? 'The discovery could not be started.';
				seenRunning = Number(result.answer?.id ?? -1);
				await fetchSurvey();
				return null;
			},
			onSmokeDetectors: () => {
				modals.close();
				goto('/gateway/smoke-detectors');
			}
		});
	}

	function openChoice() {
		modals.open(
			DiscoveryChoiceDialog,
			{
				ctx: context,
				onChoose: async (lines: number[]) => {
					const result = await post(DISCOVERY + '/lines', { lines });
					if (!result.ok) return result.reason ?? 'The choice could not be sent.';
					return null;
				}
			},
			{ id: CHOICE_DIALOG }
		);
	}

	function openResult() {
		modals.closeById(RESULT_DIALOG);
		modals.open(
			DiscoveryResultDialog,
			{
				ctx: context,
				onAddDevice: (module) => addDevice(module.id),
				onAddLine: addLine,
				onEndTest: endTest,
				onTestAgain: async (lines: number[]) => {
					const result = await post(DISCOVERY, { lines });
					if (!result.ok) return result.reason ?? 'The line tests could not be started.';
					seenRunning = Number(result.answer?.id ?? -1);
					await fetchSurvey();
					return null;
				}
			},
			{ id: RESULT_DIALOG }
		);
	}

	async function cancelDiscovery() {
		requesting = true;
		const result = await post(DISCOVERY + '/cancel');
		requesting = false;
		if (!result.ok) notifications.error(result.reason ?? 'The discovery could not be ended.', 5000);
	}

	async function dismissDiscovery() {
		const result = await post(DISCOVERY + '/dismiss');
		if (!result.ok) notifications.error(result.reason ?? 'The result could not be put away.', 5000);
		await fetchSurvey();
	}

	/** End a line test that is still on; the reason if it failed */
	async function endTest(lineId: number): Promise<string | null> {
		requesting = true;
		const result = await post(DISCOVERY + '/end-test', { lineId });
		requesting = false;
		await fetchSurvey();
		return result.ok ? null : (result.reason ?? 'The line test could not be ended.');
	}

	/** From the progress bar: a failure must not go unseen - the smoke detectors keep signalling */
	async function endTestFromBar(lineId: number) {
		const reason = await endTest(lineId);
		if (reason === null) return;
		modals.open(InfoDialog, {
			title: 'Line test not ended',
			message: `${reason} The detectors end the test by themselves after about 15 minutes.`,
			variant: 'warning',
			onDismiss: () => modals.close()
		});
	}

	// ── Adding what was found ──────────────────────────────────────────────────

	function addDevice(id: string): Promise<boolean> {
		const module = model?.byId[id];
		if (!module) return Promise.resolve(false);
		return openAddFoundDevice({
			sn: module.sn,
			lineId: module.lineId,
			rssi: module.rssi,
			rssiTime: module.rssiTime
		});
	}

	function editDevice(id: string) {
		const module = model?.byId[id];
		const device = module && geniusDevices.devices.find((d) => d.radioModule.sn >>> 0 === module.sn);
		if (device) openDeviceEditor(device);
	}

	/** Adopt an alarm line that is not registered; the list is read anew whatever came of it */
	async function addLine(lineId: number): Promise<boolean> {
		const added = await openAddAlarmLine(lineId);
		await fetchLines();
		return added;
	}

	/** Edit a registered alarm line - its name, line setting and colour */
	async function editLine(lineId: number) {
		const lines = await fetchAlarmLines();
		const line = lines?.lines.find((l) => l.id >>> 0 === lineId >>> 0);
		if (!lines || !line) {
			notifications.error('Could not load alarm lines.', 3000);
			return;
		}
		modals.open(EditAlarmLine, {
			title: 'Edit alarm line',
			titleIcon: EditIcon,
			alarmLine: line,
			existingAlarmLines: lines.lines,
			onSaveAlarmLine: async (edited: AlarmLine) => {
				modals.close();
				const saved = await postAlarmLines(
					{ ...lines, lines: lines.lines.map((l) => (l.id >>> 0 === lineId >>> 0 ? edited : l)) },
					'Alarm line updated.'
				);
				if (saved) await fetchLines();
			}
		});
	}

	function onSurveyEvent(event: RadioSurveyEvent) {
		if (event.phase === 'discovery' && event.discovery) {
			applyDiscovery(event.discovery);
		} else if (event.phase === 'changed') {
			fetchSurvey();
		}
	}

	// While a discovery runs the map fills in
	$effect(() => {
		if (!busy) return;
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
			message: 'Put every detector back to its place in the rings? The places set by hand are lost.',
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
				'Forget which detectors hear each other and how well the gateway hears them? ' +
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
			notifications.error(result.reason ?? 'The detector could not be removed.', 5000);
			return;
		}
		selected = null;
		await fetchSurvey();
	}

	onMount(async () => {
		socket.on<RadioSurveyEvent>('radio-survey', onSurveyEvent);
		await Promise.all([fetchSurvey(), fetchLines()]);
		loaded = true;
		// Opened from "Find smoke detectors" on the page Smoke Detectors
		if (page.url.searchParams.has('discover')) {
			replaceState(page.url.pathname, page.state);
			openStart();
		}
	});

	onDestroy(() => {
		socket.off('radio-survey', onSurveyEvent);
	});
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
						<p>Which detectors hear each other, and how well the gateway hears them.</p>
						<p class="mt-2">Select a detector for details, drag it to move it.</p>
					</InfoPopover>
				</span>
			{/snippet}
			{#snippet actions()}
				<div class="tooltip tooltip-bottom" data-tip="Find smoke detectors">
					<button
						class="btn btn-primary btn-md"
						aria-label="Find smoke detectors"
						disabled={!survey || busy || cc1101Status.off}
						onclick={openStart}
					>
						<Radar class="h-6 w-6" />
					</button>
				</div>
				<div class="tooltip tooltip-left" data-tip="Clear the radio survey">
					<button
						class="btn btn-error btn-md"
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
					<DiscoveryBar
						{discovery}
						receivedAt={discoveryAt}
						{alarmLines}
						busy={requesting}
						radioOff={cc1101Status.off}
						onCancel={cancelDiscovery}
						onChoose={openChoice}
						onShowResult={openResult}
						onDismiss={dismissDiscovery}
						onEndTest={endTestFromBar}
					/>

					{#if notSurveyed.length}
						<div class="text-base-content/60 text-xs" data-testid="survey-not-surveyed">
							No line test yet for {notSurveyed.map((l) => `"${l.name}"`).join(', ')}: the radio links
							between {notSurveyed.length === 1 ? 'its' : 'their'} detectors are not known.
						</div>
					{/if}
					{#if survey.full}
						<div class="text-warning text-xs">
							The radio survey is full: not everything that was heard is kept.
						</div>
					{/if}

					<div class="border-base-content/15 rounded-box relative overflow-hidden border">
						<div class="stage bg-base-200 relative flex flex-col" data-testid="survey-stage">
							<!-- A row of buttons above the drawing: the view, the filters, the handling of the map; the matrix
								has neither the filters of the map nor its handling. The buttons fill the rows one by one; a
								separator goes with the button before it -->
							<div
								use:separators
								class="border-base-content/10 flex flex-wrap items-center gap-1 border-b p-2"
								data-testid="survey-toolbar"
							>
								<div class="tooltip tooltip-bottom" use:tipInside data-tip="Map">
									<button
										class="btn btn-sm btn-square shadow-sm {mode === 'map' ? 'btn-primary' : 'bg-base-100'}"
										aria-label="Map"
										aria-pressed={mode === 'map'}
										onclick={() => {
											mode = 'map';
											remember();
										}}
									>
										<SurveyIcon class="h-4 w-4" />
									</button>
								</div>
								<div class="flex items-center gap-1">
									<div class="tooltip tooltip-bottom" use:tipInside data-tip="Matrix">
										<button
											class="btn btn-sm btn-square shadow-sm {mode === 'matrix' ? 'btn-primary' : 'bg-base-100'}"
											aria-label="Matrix"
											aria-pressed={mode === 'matrix'}
											onclick={() => {
												mode = 'matrix';
												remember();
											}}
										>
											<Matrix class="h-4 w-4" />
										</button>
									</div>
									<span class="separator" data-separator aria-hidden="true"></span>
								</div>
								<div
									class="tooltip tooltip-bottom"
									use:tipInside
									data-tip={filter.unknown
										? 'Hide unknown detectors'
										: `Show unknown detectors${unknownCount ? ` (${unknownCount})` : ''}`}
								>
									<button
										class="btn btn-sm btn-square relative shadow-sm {filter.unknown ? 'btn-primary' : 'bg-base-100'}"
										aria-label="Unknown detectors"
										aria-pressed={filter.unknown}
										onclick={() => {
											filter.unknown = !filter.unknown;
											remember();
										}}
									>
										<Unknown class="h-4 w-4" />
										{#if unknownCount}
											<!-- z-10: the count reaches over the edge of its button, and the next button would cover it -->
											<span class="badge badge-xs badge-neutral absolute -top-1.5 -right-1.5 z-10 px-1" data-testid="survey-unknown-count"
												>{unknownCount}</span
											>
										{/if}
									</button>
								</div>
								{#if onMap}
									<div class="tooltip tooltip-bottom" use:tipInside data-tip={filter.links ? 'Hide the radio links' : 'Show the radio links'}>
										<button
											class="btn btn-sm btn-square shadow-sm {filter.links ? 'btn-primary' : 'bg-base-100'}"
											aria-label="Radio links"
											aria-pressed={filter.links}
											onclick={() => {
												filter.links = !filter.links;
												remember();
											}}
										>
											<Links class="h-4 w-4" />
										</button>
									</div>
									<div class="flex items-center gap-1">
										<div class="tooltip tooltip-bottom" use:tipInside data-tip={filter.mark ? 'Do not mark weak spots' : 'Mark weak spots'}>
											<button
												class="btn btn-sm btn-square shadow-sm {filter.mark ? 'btn-primary' : 'bg-base-100'}"
												aria-label="Weak spots"
												aria-pressed={filter.mark}
												onclick={() => {
													filter.mark = !filter.mark;
													remember();
												}}
											>
												<WeakSpots class="h-4 w-4" />
											</button>
										</div>
										<span class="separator" data-separator aria-hidden="true"></span>
									</div>
									<div class="tooltip tooltip-bottom" use:tipInside data-tip="Fit the map into the window">
										<button class="btn btn-sm btn-square bg-base-100 shadow-sm" aria-label="Fit" onclick={() => fitRequest++}>
											<Fit class="h-4 w-4" />
										</button>
									</div>
									<div class="tooltip tooltip-bottom" use:tipInside data-tip="Back to the rings">
										<button
											class="btn btn-sm btn-square bg-base-100 shadow-sm"
											aria-label="Back to the rings"
											disabled={survey.positions.length === 0}
											onclick={confirmBackToRings}
										>
											<Rings class="h-4 w-4" />
										</button>
									</div>
									<div
										class="tooltip tooltip-bottom"
										use:tipInside
										data-tip={survey.locked ? 'Unlock the arrangement' : 'Lock the arrangement'}
									>
										<button
											class="btn btn-sm btn-square shadow-sm {survey.locked ? 'btn-primary' : 'bg-base-100'}"
											aria-label="Lock the arrangement"
											aria-pressed={survey.locked}
											onclick={() => setLocked(!survey?.locked)}
										>
											{#if survey.locked}<Locked class="h-4 w-4" />{:else}<Unlocked class="h-4 w-4" />{/if}
										</button>
									</div>
								{/if}
							</div>
							<!-- The map takes the colour of its surface from here -->
							<div
								bind:this={mapArea}
								class="map-area bg-base-200 relative min-h-0"
								style={areaHeight ? `height: ${areaHeight}px` : ''}
							>
								{#if view.modules.length === 0 && hiddenUnknown > 0}
									<div class="text-base-content/60 flex flex-col items-start gap-3 p-6" data-testid="survey-hidden-unknown">
										<p>
											{hiddenUnknown} unknown detector{hiddenUnknown === 1 ? ' is' : 's are'} hidden.
										</p>
										<button
											class="btn btn-sm btn-primary"
											onclick={() => {
												filter.unknown = true;
												remember();
											}}
										>
											<Eye class="h-4 w-4" /> Show unknown detectors
										</button>
									</div>
								{:else if view.modules.length === 0}
									<p class="text-base-content/60 p-6">
										No detectors to show. Register detectors, or find them over the radio
										with "Find smoke detectors".
									</p>
								{:else if mode === 'map'}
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
								<button
									type="button"
									class="sizer"
									title="Drag to change the height. Double-click for the usual height."
									aria-label="Height of the drawing"
									data-testid="survey-height"
									onpointerdown={sizeStart}
									onpointermove={sizeMove}
									onpointerup={sizeEnd}
									onpointercancel={sizeEnd}
									ondblclick={sizeReset}
									onkeydown={sizeKey}
								>
									<svg viewBox="0 0 16 4" width="16" height="4" aria-hidden="true" fill="currentColor">
										<circle cx="2" cy="2" r="1.5" /><circle cx="8" cy="2" r="1.5" /><circle cx="14" cy="2" r="1.5" />
									</svg>
								</button>
							</div>
							<!-- The alarm lines of the survey: what their colours stand for, and the choice of what is shown -->
							<SurveyLines
								{model}
								unknown={filter.unknown}
								chosen={filter.lines}
								onToggle={toggleLine}
								onShowAll={showAllLines}
								onAdoptLine={addLine}
								onEditLine={editLine}
								tip={tipInside}
							/>
						</div>
						{#if selected && view.byId[selected]}
							<!-- On the map the details float in its corner; below a matrix or on a narrow screen they follow it -->
							<aside
								bind:this={detailsElement}
								class="details border-base-content/15 relative border-t p-3 {mode === 'map' ? 'floating' : ''}"
								class:moves={placeMoves && !dragging}
								style={`--map-top: ${mapTop}px;${mapHeight ? ` --map-height: ${mapHeight}px;` : ''}${place ? ` left: ${place.x}px; top: ${place.y + mapTop}px; right: auto` : ''}`}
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
								<SurveyDetails
									{view}
									{selected}
									onForget={forget}
									onAddDevice={addDevice}
									onEditDevice={editDevice}
									onAddLine={addLine}
									onClose={() => (selected = null)}
								/>
							</aside>
						{/if}
					</div>

					<!-- It names the signs of the map; the matrix explains itself below it -->
					{#if onMap}
						<div data-testid="survey-legend">
							<Collapsible open={true} class="max-w-none! overflow-visible! shadow-lg">
								{#snippet icon()}
									<IconLegend class="h-6 w-6" />
								{/snippet}
								{#snippet title()}
									<span>Legend</span>
								{/snippet}
								<div class="px-4"><SurveyLegend {view} /></div>
							</Collapsible>
						</div>
					{/if}
				</div>
			{/if}
		</SettingsCard>
	</div>
{/if}

<style>
	/* The drawing has its height, the buttons above and the alarm lines below take what they need */
	.map-area {
		height: max(440px, calc(100vh - 30rem));
	}
	/* The grip the height of the drawing is changed by: a tab in the middle of the line between the
	   drawing and the alarm lines. Only the tab reacts, not the whole line */
	.sizer {
		position: absolute;
		left: 50%;
		bottom: -5px;
		z-index: 5;
		display: flex;
		align-items: center;
		justify-content: center;
		width: 3.5rem;
		height: 10px;
		transform: translateX(-50%);
		border: 1px solid color-mix(in oklab, var(--color-base-content) 25%, transparent);
		border-radius: 9999px;
		background: var(--color-base-100);
		box-shadow: 0 1px 2px rgb(0 0 0 / 0.12);
		color: color-mix(in oklab, var(--color-base-content) 55%, transparent);
		cursor: ns-resize;
		touch-action: none;
		user-select: none;
		outline: none;
	}
	.sizer:hover,
	.sizer:active {
		border-color: color-mix(in oklab, var(--color-base-content) 50%, transparent);
		color: var(--color-base-content);
	}
	.sizer:focus-visible {
		border-color: var(--color-primary);
		color: var(--color-primary);
	}
	/* Between the groups of buttons above the map */
	.separator {
		align-self: center;
		width: 1px;
		height: 1.5rem;
		margin-inline: 0.25rem;
		background: color-mix(in oklab, var(--color-base-content) 25%, transparent);
	}
	.stage :global(.tooltip.tip-from-start::before) {
		left: 0;
		transform: translateY(var(--tt-pos, -0.25rem));
	}
	.stage :global(.tooltip.tip-from-end::before) {
		left: auto;
		right: 0;
		transform: translateY(var(--tt-pos, -0.25rem));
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
		/* On the drawing, below the row of buttons */
		.details.floating {
			position: absolute;
			top: calc(var(--map-top, 0px) + 0.5rem);
			right: 0.5rem;
			z-index: 10;
			width: 20.5rem;
			max-height: calc(var(--map-height, calc(100% - var(--map-top, 0px))) - 1rem);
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
