<script lang="ts">
	import { onMount, tick } from 'svelte';
	import { scale } from 'svelte/transition';
	import { backOut, cubicIn } from 'svelte/easing';
	import type { Component } from 'svelte';
	import { page } from '$app/state';
	import { user } from '$lib/stores/user';
	import { socket } from '$lib/stores/socket';
	import type { LogEvent, LogLine, LogRead } from '$lib/types/models';
	import { LOG_LEVELS, logLevelLetter, logLevelName } from '$lib/utils/logLevels';
	import SettingsCard from '$lib/components/SettingsCard.svelte';
	import Spinner from '$lib/components/Spinner.svelte';
	import NoteBox from '$lib/components/NoteBox.svelte';
	import InfoPopover from '$lib/components/InfoPopover.svelte';
	import { formatDateTime } from '$lib/utils/formatDate';
	import IconLog from '~icons/tabler/logs';
	import IconDownload from '~icons/tabler/download';
	import IconClear from '~icons/tabler/eraser';
	import IconNewest from '~icons/tabler/arrow-bar-to-down';
	import IconError from '~icons/tabler/circle-x';
	import IconWarning from '~icons/tabler/alert-triangle';

	interface Props {
		isAdmin: boolean;
	}

	let { isAdmin }: Props = $props();

	/** Lines the page keeps, and lines it draws - the download has all that are kept. */
	const MAX_KEPT = 4000;
	const MAX_DRAWN = 1000;
	/** A start of the gateway this much later than the one known is another start (ms). */
	const RESTART_MS = 3000;

	type Entry = {
		/** Unique on the page (the gateway counts its lines from 1 again after a restart). */
		key: number;
		level: number;
		/** Time of day in ms since 1970, as far as the clocks of gateway and browser tell. */
		time: number;
		tag: string;
		message: string;
		/** A note of the page between the lines, not a log line. */
		note?: boolean;
	};

	let entries = $state.raw<Entry[]>([]);
	let loaded = $state(false);
	let failed = $state(false);
	/** The highest level this user may read; null until the gateway answered. */
	let allowed = $state<number | null>(null);

	/** Up to Info to begin with: Debug and Verbose are many lines, shown when asked for. */
	let showLevel = $state(3);
	/** The quick filter: only the lines of this one level (1 = error, 2 = warning); 0 = off. */
	let onlyLevel = $state(0);
	let filterText = $state('');
	let follow = $state(true);
	let viewport = $state<HTMLElement>();

	// Where the page is in the numbering of the gateway, and the gateway's clock
	let position = 0;
	let nextKey = 1;
	/** Time of day at which the gateway started - the smallest value seen is the one with the least delay. */
	let startedAt = Number.MAX_SAFE_INTEGER;
	/** One after the other: an event that arrives while lines are fetched waits for them. */
	let queue: Promise<void> = Promise.resolve();

	const shown = $derived.by(() => {
		const needle = filterText.trim().toLowerCase();
		const matching = entries.filter(
			(entry) =>
				entry.note ||
				((onlyLevel > 0 ? entry.level === onlyLevel : entry.level <= showLevel) &&
					(needle === '' ||
						entry.message.toLowerCase().includes(needle) ||
						entry.tag.toLowerCase().includes(needle)))
		);
		return matching;
	});
	const drawn = $derived(shown.length > MAX_DRAWN ? shown.slice(shown.length - MAX_DRAWN) : shown);

	/** The time of the oldest line the page holds: the list does not reach back further. */
	const since = $derived(entries.length > 0 ? formatDateTime(new Date(entries[0].time)) : '');

	/** Errors and warnings among the lines the page holds - whatever the filters show of them. */
	const found = $derived.by(() => {
		let errors = 0;
		let warnings = 0;
		for (const entry of entries) {
			if (entry.note) continue;
			if (entry.level === 1) errors++;
			else if (entry.level === 2) warnings++;
		}
		return { errors, warnings };
	});

	function headers(): HeadersInit {
		return {
			Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic'
		};
	}

	/**
	 * The gateway's uptime with an answer or an event, and when that got here. Returns true if the
	 * gateway started anew since.
	 *
	 * Every message tells when the gateway started: when it got here minus the uptime in it. The
	 * messages of one run agree on that but for the time they were on their way. After a restart
	 * the start is later - by the time the gateway ran before, at least. (Not by comparing the
	 * uptime with the one before: events wait here while lines are fetched and are looked at after
	 * an answer that is seconds younger.)
	 */
	function noteClock(deviceNow: number, arrived: number): boolean {
		const started = arrived - deviceNow;
		const restarted = started > startedAt + RESTART_MS;
		startedAt = restarted ? started : Math.min(startedAt, started);
		return restarted;
	}

	function toEntry(line: LogLine): Entry {
		const [, ms, level, text] = line;
		// "tag: message" - what has no tag (a line not written by a log macro) is all message
		const colon = text.indexOf(': ');
		const hasTag = colon > 0 && colon <= 32 && !text.slice(0, colon).includes(' ');
		return {
			key: nextKey++,
			level,
			time: startedAt + ms,
			tag: hasTag ? text.slice(0, colon) : '',
			message: hasTag ? text.slice(colon + 2) : text
		};
	}

	function add(fresh: Entry[]) {
		if (fresh.length === 0) return;
		const next = entries.concat(fresh);
		entries = next.length > MAX_KEPT ? next.slice(next.length - MAX_KEPT) : next;
		if (follow) scrollToNewest();
	}

	function append(lines: LogLine[]) {
		add(lines.filter((line) => line[0] > position).map(toEntry));
	}

	function restarted() {
		position = 0;
		add([
			{
				key: nextKey++,
				level: 0,
				time: Date.now(),
				tag: '',
				message: 'The gateway restarted',
				note: true
			}
		]);
	}

	/** Fetch what the gateway holds after `position`. */
	async function catchUp() {
		for (let request = 0; request < 100; request++) {
			const response = await fetch(`/rest/log?after=${position}`, { headers: headers() });
			if (!response.ok) throw new Error(String(response.status));
			const arrived = Date.now();
			const data = (await response.json()) as LogRead;
			allowed = data.allowed;
			// A user who gets less than Info starts at the highest level on offer - a level that is not
			// on offer would leave the field empty
			if (allowed > 0 && showLevel > allowed) showLevel = allowed;
			if (noteClock(data.now, arrived) && position > 0) {
				restarted(); // the answer is for a number of the run before: ask again from the start
				continue;
			}
			append(data.lines);
			position = data.next;
			if (!data.more) break;
		}
	}

	async function handleEvent(data: LogEvent, arrived: number) {
		if (noteClock(data.now, arrived) && position > 0) restarted();
		if (data.prev > position) await catchUp();
		append(data.lines);
		position = Math.max(position, data.last);
	}

	async function scrollToNewest() {
		await tick();
		if (viewport) viewport.scrollTop = viewport.scrollHeight;
	}

	/** Switch the quick filter; a view that follows the newest line stays at it. */
	function showOnly(level: number) {
		onlyLevel = level;
		if (follow) scrollToNewest();
	}

	function onScroll() {
		if (!viewport) return;
		follow = viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 40;
	}

	/**
	 * The button to the newest line comes as a dot that grows a little past its size and settles, and
	 * goes by shrinking to a dot. At once for a user who asked the system for less motion.
	 */
	const calm =
		typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
	const popIn = { start: 0, opacity: 1, duration: calm ? 0 : 350, easing: backOut };
	const popOut = { start: 0, opacity: 1, duration: calm ? 0 : 200, easing: cubicIn };

	function jumpToNewest() {
		follow = true;
		scrollToNewest();
	}

	const two = (value: number) => String(value).padStart(2, '0');

	function timeOfDay(time: number): string {
		const date = new Date(time);
		return `${two(date.getHours())}:${two(date.getMinutes())}:${two(date.getSeconds())}.${String(date.getMilliseconds()).padStart(3, '0')}`;
	}

	function dateAndTime(time: number): string {
		const date = new Date(time);
		return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())} ${timeOfDay(time)}`;
	}

	/** The lines shown, as a text file in the format of the log files of the gateway. */
	function download() {
		const text = shown
			.map((entry) =>
				entry.note
					? `--- ${entry.message} (${dateAndTime(entry.time)}) ---`
					: `${logLevelLetter(entry.level)} (${dateAndTime(entry.time)}) ${entry.tag ? entry.tag + ': ' : ''}${entry.message}`
			)
			.join('\n');
		const url = URL.createObjectURL(new Blob([text + '\n'], { type: 'text/plain' }));
		const link = document.createElement('a');
		link.href = url;
		link.download = `log-${dateAndTime(Date.now()).replace(/[: ]/g, '-').slice(0, 19)}.txt`;
		document.body.appendChild(link);
		link.click();
		document.body.removeChild(link);
		URL.revokeObjectURL(url);
	}

	function clear() {
		entries = [];
	}

	const levelClass: Record<number, string> = {
		1: 'text-error',
		2: 'text-warning',
		3: '',
		4: 'opacity-70',
		5: 'opacity-50'
	};

	onMount(() => {
		const enqueue = (work: () => Promise<void>) => {
			queue = queue.then(work).catch((error) => {
				console.error('Error on reading the log:', error);
				failed = !loaded;
			});
		};
		enqueue(async () => {
			await catchUp();
			loaded = true;
			scrollToNewest();
		});
		// Administrators get every line, the others a stream of their own up to the guest level
		const unsubscribe = socket.on<LogEvent>(isAdmin ? 'log' : 'log-guest', (data) => {
			const arrived = Date.now(); // now, not when its turn comes
			enqueue(() => handleEvent(data, arrived));
		});
		return unsubscribe;
	});
</script>

{#snippet quickFilter(
	level: number,
	count: number,
	name: string,
	/** The class that fills the icon while there is a count. */
	filled: string,
	Icon: Component<{ class?: string }>
)}
	{@const active = onlyLevel === level}
	<!-- With a count: a quiet outline on the ground of the card, so that it reads as something to
	     click; a light ground while it is the filter. Without one there is nothing to click: no
	     frame, grey -->
	{@const look = active
		? 'border-base-content/20 bg-base-100'
		: count > 0
			? 'border-base-content/20 hover:bg-base-100/60 bg-transparent'
			: 'btn-ghost opacity-50'}
	<div class="tooltip" data-tip={active ? 'Show all lines again' : `Show the ${name}s only`}>
		<button
			type="button"
			class="btn btn-sm gap-1 px-2 font-normal shadow-none {look}"
			aria-pressed={active}
			disabled={count === 0 && !active}
			onclick={() => showOnly(active ? 0 : level)}
			data-testid="log-only-{name}s"
		>
			<Icon class="h-5 w-5 shrink-0 {count > 0 ? `text-neutral-900 ${filled}` : ''}" />
			{count.toLocaleString('en')}
			{count === 1 ? name : `${name}s`}
		</button>
	</div>
{/snippet}

<SettingsCard collapsible={false} maxwidth="max-w-6xl" overflowX="visible" overflowY="visible">
	{#snippet icon()}
		<IconLog class="h-6 w-6" />
	{/snippet}
	{#snippet title()}
		<span class="inline-flex items-center gap-2">
			Log
			<InfoPopover label="About the log">
				<p>
					What the gateway logged since its last start - the newest lines of it, if there were many.
				</p>
				<!-- The settings are for administrators -->
				{#if isAdmin}
					<p class="mt-2">
						A log that reaches further back is kept once Flash Memory is switched on in the Log
						Settings.
					</p>
				{/if}
			</InfoPopover>
		</span>
	{/snippet}
	{#snippet actions()}
		<div class="tooltip tooltip-left" data-tip="Save the lines shown to a file">
			<button
				class="btn btn-primary btn-md"
				aria-label="Save the lines shown to a file"
				onclick={download}
				disabled={shown.length === 0}
				data-testid="log-download"
			>
				<IconDownload class="h-6 w-6" />
			</button>
		</div>
		<div class="tooltip tooltip-left" data-tip="Empty this view - the gateway keeps its lines">
			<button
				class="btn btn-error btn-md"
				aria-label="Empty this view"
				onclick={clear}
				disabled={entries.length === 0}
				data-testid="log-clear"
			>
				<IconClear class="h-6 w-6" />
			</button>
		</div>
	{/snippet}

	{#if failed}
		<NoteBox tone="warning">The log could not be read.</NoteBox>
	{:else if !loaded}
		<Spinner />
	{:else if allowed === 0}
		<NoteBox tone="info">
			<span data-testid="log-not-allowed">Reading the log is not enabled for your account.</span>
		</NoteBox>
	{:else}
		<div class="flex flex-wrap items-center gap-2">
			<!-- Dimmed while a quick filter next to it decides what is shown; choosing a level here ends it -->
			<label class="input input-sm w-auto pl-2 {onlyLevel > 0 ? 'opacity-50' : ''}">
				<span class="opacity-60">Show up to</span>
				<select
					class="h-full border-none bg-transparent ps-1 pe-1 outline-none"
					bind:value={showLevel}
					onchange={() => showOnly(0)}
					data-testid="log-show-level"
				>
					{#each LOG_LEVELS.filter((level) => allowed === null || level.value <= allowed) as level}
						<option value={level.value}>{level.name}</option>
					{/each}
				</select>
			</label>
			<input
				type="search"
				class="input input-sm min-w-40 flex-1"
				placeholder="Filter by text"
				bind:value={filterText}
				data-testid="log-filter"
			/>
			<!-- The errors and warnings among the lines held, as under Flash Memory: grey while there are
			     none, the icon filled with colour otherwise. A click shows the lines of that level only,
			     a second one all again -->
			<div class="flex items-center gap-1">
				{@render quickFilter(1, found.errors, 'error', '[&>path]:fill-error', IconError)}
				{@render quickFilter(2, found.warnings, 'warning', '[&>path]:fill-warning', IconWarning)}
			</div>
		</div>

		<!-- w-0 min-w-full: a long word in a line must not make the card wider than the screen -->
		<div class="relative w-0 min-w-full">
			<div
				bind:this={viewport}
				onscroll={onScroll}
				class="rounded-box border-base-content/20 bg-base-100 h-[60vh] overflow-auto border px-2 py-1 font-mono text-xs leading-5"
				data-testid="log-lines"
			>
				{#each drawn as entry (entry.key)}
					{#if entry.note}
						<div class="text-info my-1 border-t border-dashed pt-1 text-center">
							{entry.message} - {timeOfDay(entry.time)}
						</div>
					{:else}
						<div
							class="flex gap-2 whitespace-pre-wrap {levelClass[entry.level] ?? ''}"
							data-level={entry.level}
						>
							<span class="shrink-0 opacity-60" title={dateAndTime(entry.time)}
								>{timeOfDay(entry.time)}</span
							>
							<span class="shrink-0 font-bold" title={logLevelName(entry.level)}
								>{logLevelLetter(entry.level)}</span
							>
							<span class="min-w-0 break-words">
								{#if entry.tag}<span class="text-primary">{entry.tag}</span
									>{': '}{/if}{entry.message}
							</span>
						</div>
					{/if}
				{:else}
					<div class="py-2 text-center opacity-60">
						{entries.length === 0 ? 'No lines yet' : 'No line matches'}
					</div>
				{/each}
			</div>
			{#if !follow}
				<div
					class="tooltip tooltip-left absolute right-6 bottom-4"
					data-tip="Go to the newest line"
					in:scale={popIn}
					out:scale={popOut}
				>
					<button
						class="btn btn-primary btn-circle btn-md shadow-lg"
						aria-label="Go to the newest line"
						onclick={jumpToNewest}
						data-testid="log-newest"
					>
						<IconNewest class="h-6 w-6" />
					</button>
				</div>
			{/if}
		</div>
		<!-- How many lines, and since when: the list holds what the gateway still has, not every line it
		     ever logged.
		     w-0 min-w-full: the card sizes itself to its content - the text wraps instead of widening it -->
		<div class="w-0 min-w-full text-sm opacity-75" data-testid="log-count">
			{#if drawn.length < shown.length}
				The last {drawn.length} of {shown.length} lines
			{:else}
				{shown.length} {shown.length === 1 ? 'line' : 'lines'}
			{/if}
			{#if since}
				<span data-testid="log-since">since {since}</span>
			{/if}
			{#if shown.length < entries.length}
				({entries.length - shown.length} hidden by the filter)
			{/if}
		</div>
	{/if}
</SettingsCard>
