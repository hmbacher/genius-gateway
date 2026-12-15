<script lang="ts">
	import { modals, type ModalProps } from 'svelte-modals';
	import { focusTrap } from 'svelte-focus-trap';
	import { fly } from 'svelte/transition';
	import { breakingChangeHtml, type BreakingRelease } from '$lib/utils/githubRelease';
	import Breaking from '~icons/tabler/alert-octagon';
	import Cancel from '~icons/tabler/x';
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

	const version = (v: string) => (/^v/i.test(v) ? v : 'v' + v);
	const titleId = `breaking-changes-title-${Math.random().toString(36).slice(2)}`;
</script>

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
			<div class="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain text-sm">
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
						{#each release.changes as change}
							{@const shown = breakingChangeHtml(change)}
							<div
								class="border-base-content/10 mt-2 space-y-1.5 border-t pt-2 break-words"
								data-testid="breaking-change"
							>
								{#if shown.title}
									<p class="font-semibold">{@html shown.title}</p>
								{/if}
								{@html shown.body}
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
				<label class="label cursor-pointer items-center justify-start gap-2 whitespace-normal">
					<input
						type="checkbox"
						class="toggle toggle-primary shrink-0"
						bind:checked={read}
						data-testid="breaking-read"
					/>
					<span class="text-base-content">I have read the breaking changes</span>
				</label>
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
