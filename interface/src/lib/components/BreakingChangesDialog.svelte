<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import { focusTrap } from 'svelte-focus-trap';
	import { fly, slide } from 'svelte/transition';
	import { cubicOut } from 'svelte/easing';
	import { SvelteSet } from 'svelte/reactivity';
	import { breakingChangeHtml, type BreakingRelease } from '$lib/utils/githubRelease';
	import Breaking from '~icons/tabler/alert-octagon';
	import Cancel from '~icons/tabler/x';
	import Check from '~icons/tabler/check';
	import Down from '~icons/tabler/chevron-down';
	import CloudDown from '~icons/tabler/cloud-download';
	import ExternalLink from '~icons/tabler/external-link';
	import WarningIcon from '~icons/tabler/alert-triangle';

	interface Props extends ModalProps {
		/** The installed version, empty if it is not known */
		from: string;
		/** The release that is going to be installed */
		to: string;
		/** The breaking changes of that release and of the ones the update skips, oldest first */
		releases: BreakingRelease[];
		/** The firmware file was built for another board */
		incompatible?: boolean;
		onConfirm: () => void;
	}

	let { isOpen, from, to, releases, incompatible = false, onConfirm }: Props = $props();

	let read = $state(false);

	// Each breaking change is a section that opens and closes, one open at a time. The dialog starts
	// with the first one open, and the switch "I have read" works once every section was open.
	const key = (tag: string, index: number) => `${tag}#${index}`;
	const firstKey = () => (releases[0]?.changes.length ? key(releases[0].tag, 0) : '');
	const total = $derived(releases.reduce((sum, release) => sum + release.changes.length, 0));
	const start = firstKey();
	let open = $state(start);
	const seen = new SvelteSet<string>(start ? [start] : []);
	const unseen = $derived(total - seen.size);

	function toggle(id: string) {
		open = open === id ? '' : id;
		if (open) seen.add(open);
	}

	// The dialog does not shrink when a long section closes: it would jump about under the pointer
	let listHeight = $state(0);
	let keptHeight = $state(0);
	$effect(() => {
		if (listHeight > keptHeight) keptHeight = listHeight;
	});

	const version = (v: string) => (/^v/i.test(v) ? v : 'v' + v);
	const titleId = `breaking-changes-title-${Math.random().toString(36).slice(2)}`;
</script>

<svelte:window onresize={() => (keptHeight = 0)} />

{#if isOpen}
	<div
		role="dialog"
		aria-modal="true"
		aria-labelledby={titleId}
		class="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-4"
		transition:fly={{ y: 50 }}
		use:focusTrap
		data-testid="breaking-changes"
	>
		<div
			class="rounded-box bg-base-100 shadow-secondary/30 pointer-events-auto flex max-h-[85vh] w-full max-w-xl flex-col p-4 shadow-lg"
		>
			<h2 id={titleId} class="text-base-content flex items-center gap-2 text-start text-2xl font-bold">
				<Breaking class="text-error h-7 w-7 flex-shrink-0" />Breaking changes
			</h2>
			<div class="divider my-2"></div>
			<div
				class="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain text-sm"
				style:min-height={keptHeight ? `${keptHeight}px` : undefined}
				bind:clientHeight={listHeight}
			>
				<p class="text-base" data-testid="breaking-intro">
					{#if from}
						The update from <strong>{version(from)}</strong> to <strong>{version(to)}</strong>
					{:else}
						The update to <strong>{version(to)}</strong>
					{/if}
					changes how the gateway works in a way that needs your attention. Read this before you
					update.
				</p>
				{#each releases as release (release.tag)}
					<section
						class="rounded-box border-error/40 bg-error/5 border p-3"
						data-testid="breaking-release"
						data-release={release.tag}
					>
						<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
							<h3 class="text-base font-semibold">{release.name}</h3>
							<a
								href={release.url}
								class="link link-hover inline-flex items-center gap-1 text-xs"
								target="_blank"
								rel="noopener noreferrer">Release notes<ExternalLink class="h-3.5 w-3.5" /></a
							>
						</div>
						{#each release.changes as change, index}
							{@const shown = breakingChangeHtml(change)}
							{@const id = key(release.tag, index)}
							{@const isShown = open === id}
							<div
								class="border-base-content/10 mt-2 border-t pt-2 break-words"
								data-testid="breaking-change"
								data-open={isShown}
								data-seen={seen.has(id)}
							>
								<button
									type="button"
									class="flex w-full cursor-pointer items-start gap-2 text-start"
									aria-expanded={isShown}
									onclick={() => toggle(id)}
									data-testid="breaking-change-title"
								>
									<span
										class="min-w-0 flex-1 font-semibold {shown.titled
											? ''
											: 'line-clamp-1'}">{@html shown.title}</span
									>
									<Check
										class="text-success h-5 w-5 shrink-0 {seen.has(id) ? '' : 'invisible'}"
									/>
									<Down
										class="h-5 w-5 shrink-0 transition-transform duration-300 ease-in-out {isShown
											? 'rotate-180'
											: ''}"
									/>
								</button>
								{#if isShown}
									<div
										class="space-y-1.5 pt-1.5"
										transition:slide={{ duration: 300, easing: cubicOut }}
										onintroend={(event) =>
											(event.currentTarget as HTMLElement).parentElement?.scrollIntoView({
												block: 'nearest',
												behavior: 'smooth'
											})}
										data-testid="breaking-change-text"
									>
										{@html shown.body}
									</div>
								{/if}
							</div>
						{/each}
					</section>
				{/each}
				{#if incompatible}
					<div class="alert alert-error alert-soft" data-testid="breaking-incompatible">
						<WarningIcon class="h-5 w-5 shrink-0" />
						<span
							>This firmware was built for a different hardware target. Flashing an incompatible
							firmware may brick your device.</span
						>
					</div>
				{/if}
			</div>
			<div class="divider my-2"></div>
			<!-- "fieldset" as in the other forms: it sets the size of the label -->
			<div class="fieldset py-0">
				<label
					class="label items-center justify-start gap-2 whitespace-normal {unseen > 0
						? ''
						: 'cursor-pointer'}"
				>
					<input
						type="checkbox"
						class="toggle toggle-primary shrink-0"
						bind:checked={read}
						disabled={unseen > 0}
						data-testid="breaking-read"
					/>
					<span class="text-base-content">I have read the breaking changes</span>
				</label>
				{#if total > 1}
					<!-- (keeps its line when it has nothing to say: the buttons below stay where they are) -->
					<p
						class="text-base-content/70 text-xs {unseen > 0 ? '' : 'invisible'}"
						data-testid="breaking-unseen"
					>
						{unseen} of {total} not opened yet
					</p>
				{/if}
			</div>
			<div class="mt-3 flex justify-end gap-2">
				<button class="btn btn-primary inline-flex items-center" onclick={() => modals.close()}>
					<Cancel class="h-5 w-5" /><span>Abort</span>
				</button>
				<button
					class="btn {incompatible ? 'btn-error' : 'btn-warning'} inline-flex items-center"
					disabled={!read}
					onclick={onConfirm}
					data-testid="breaking-update"
				>
					<CloudDown class="h-5 w-5" /><span>{incompatible ? 'Update anyway' : 'Update'}</span>
				</button>
			</div>
		</div>
	</div>
{/if}
