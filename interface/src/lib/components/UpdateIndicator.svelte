<script lang="ts">
	import { page } from '$app/state';
	import { modals } from 'svelte-modals';
	import type { ModalComponent } from 'svelte-modals';
	import { user } from '$lib/stores/user';
	import { notifications } from '$lib/components/toasts/notifications';
	import {
		githubFailureText,
		breakingChangesBetween,
		type BreakingRelease
	} from '$lib/utils/githubRelease';
	import BreakingChangesDialog from '$lib/components/BreakingChangesDialog.svelte';
	import ConfirmDialog from '$lib/components/ConfirmDialog.svelte';
	import Firmware from '~icons/tabler/refresh-alert';
	import Cancel from '~icons/tabler/x';
	import CloudDown from '~icons/tabler/cloud-download';
	import CloudOff from '~icons/tabler/cloud-off';
	import CloudCheck from '~icons/tabler/cloud-check';
	import Loader from '~icons/tabler/loader-2';
	import FirmwareUpdateDialog from '$lib/components/FirmwareUpdateDialog.svelte';
	import { telemetry } from '$lib/stores/telemetry';
	import { firmware } from '$lib/stores/firmware';
	import { onMount } from 'svelte';

	interface Props {
		update?: boolean;
	}

	let { update = $bindable(false) }: Props = $props();

	let firmwareVersion: string = $state('');
	let firmwareDownloadLink: string;
	let githubError: boolean = $state(false);
	// Why the check failed: GitHub not reachable, or its limit of requests used up - told apart
	let githubErrorText: string = $state('');
	let githubErrorCode: string = $state('');
	let loading: boolean = $state(true);

	// The release check runs for administrators only (and only with the download feature). For other
	// users nothing is shown - a spinner would wait for a check that never comes.
	let canCheck = $derived(
		page.data.features.download_firmware && (!page.data.features.security || $user.admin)
	);

	async function getGithubAPI(manual = false) {
		// Use backend endpoint instead of direct GitHub API call
		const githubUrl = `/rest/github-release`;
		loading = true;
		try {
			const response = await fetch(githubUrl, {
				method: 'GET',
				headers: {
					Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
			
			if (!response.ok) {
				notifications.error(`Failed to check for updates: HTTP ${response.status}`, 5000);
				githubErrorText = `The gateway did not answer the release check (HTTP ${response.status})`;
				githubErrorCode = 'gateway';
				githubError = true;
				return;
			}
			
			const results = await response.json();

			// Check if backend successfully queried GitHub
			if (!results.success) {
				githubErrorText = githubFailureText(results);
				githubErrorCode = results.error_code ?? '';
				notifications.warning(`Update check failed: ${githubErrorText}`, 6000);
				console.warn('GitHub API error:', results.error_code, results.error);
				githubError = true;
				return;
			}

			// Success - clear any previous error state
			githubError = false;
			update = false;
			firmwareVersion = '';

			// Populate shared firmware store for other components
			firmware.setFromGithubRelease(results);

			if (results.update_available && results.download_url) {
				update = true;
				firmwareVersion = results.tag_name;
				firmwareDownloadLink = results.download_url;
				notifications.info('Firmware update available.', 5000);
			} else if (manual) {
				// Only acknowledge with a toast on a user-initiated re-check, not the hourly poll
				notifications.success('Firmware is up to date.', 4000);
			}
		} catch (error) {
			const errorMsg = error instanceof Error ? error.message : 'Unknown error';
			notifications.error(`Cannot reach backend: ${errorMsg}`, 5000);
			console.error('Update check error:', error);
			githubErrorText = 'The gateway did not answer the release check';
			githubErrorCode = 'gateway';
			githubError = true;
		} finally {
			loading = false;
		}
	}

	async function postGithubDownload(url: string) {
		// What an update before this one left behind is not what the dialog of this one shows
		telemetry.setOTAStatus({ status: 'none', progress: 0, error: '' });
		try {
			const apiResponse = await fetch('/rest/downloadUpdate', {
				method: 'POST',
				headers: {
					Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				},
				body: JSON.stringify({ download_url: url })
			});
			// The update dialog is open and waits for the gateway's reports: it is told, or it would wait for ever
			if (!apiResponse.ok) {
				telemetry.otaStartFailed(`Failed to start firmware download (HTTP ${apiResponse.status})`);
			}
		} catch (error) {
			console.error('Error:', error);
			telemetry.otaStartFailed('Failed to start firmware download');
		}
	}

	onMount(() => {
		if (canCheck) {
			getGithubAPI();
			const interval = setInterval(
				async () => {
					getGithubAPI();
				},
				60 * 60 * 1000
			); // once per hour
			return () => clearInterval(interval);
		}
	});

	/**
	 * The breaking changes the update to the latest release brings - its own and those of the
	 * releases it skips. null if the releases could not be fetched.
	 */
	async function getBreakingChanges(): Promise<BreakingRelease[] | null> {
		try {
			const response = await fetch('/rest/github-release?all=true', {
				method: 'GET',
				headers: {
					Authorization: page.data.features.security ? 'Bearer ' + $user.bearer_token : 'Basic',
					'Content-Type': 'application/json'
				}
			});
			if (!response.ok) return null;
			const results = await response.json();
			if (results.success === false || !Array.isArray(results.releases)) return null;
			const latest = results.releases.find(
				(release: { tag_name: string }) => release.tag_name.replace(/^v/i, '') === firmwareVersion
			);
			if (!latest) return null;
			return breakingChangesBetween(results.releases, $firmware.currentVersion, latest.tag_name);
		} catch (error) {
			console.error('Release notes check error:', error);
			return null;
		}
	}

	async function confirmGithubUpdate(url: string) {
		loading = true;
		const breaking = await getBreakingChanges();
		loading = false;

		if (breaking && breaking.length > 0) {
			modals.open(BreakingChangesDialog as unknown as ModalComponent<any>, {
				from: $firmware.currentVersion,
				to: firmwareVersion,
				releases: breaking,
				onConfirm: () => {
					modals.close();
					postGithubDownload(url);
					modals.open(FirmwareUpdateDialog, {
						title: 'Downloading Firmware'
					});
				}
			});
			return;
		}

		modals.open(ConfirmDialog as unknown as ModalComponent<any>, {
			title: 'Confirm flashing new firmware to the device',
			message:
				'Are you sure you want to overwrite the existing firmware with a new one?' +
				(breaking === null
					? '<br><br><strong>The release notes could not be checked for breaking changes.</strong> Read them before you update.'
					: ''),
			labels: {
				cancel: { label: 'Abort', icon: Cancel },
				confirm: { label: 'Update', icon: CloudDown }
			},
			onConfirm: () => {
				postGithubDownload(url);
				modals.open(FirmwareUpdateDialog, {
					title: 'Downloading Firmware'
				});
			}
		});
	}
</script>

{#if !canCheck}
	<!-- no release check for this user -->
{:else if loading}
	<div class="tooltip tooltip-left" data-tip="Checking for updates...">
		<Loader class="h-7 w-7 animate-spin opacity-50" />
	</div>
{:else if update}
	<button
		class="btn btn-square btn-ghost h-9 w-9 tooltip tooltip-left"
		data-tip="Update to version {firmwareVersion}"
		onclick={() => confirmGithubUpdate(firmwareDownloadLink)}
	>
		<span
			class="indicator-item indicator-top indicator-center badge badge-info badge-xs top-2 scale-75 lg:top-1"
		>{firmwareVersion}</span>
		<Firmware class="h-7 w-7" />
	</button>
{:else if githubError}
	<button
		class="btn btn-square btn-ghost h-9 w-9 tooltip tooltip-left"
		data-tip={githubErrorText}
		data-update-check-failed={githubErrorCode}
		onclick={() => getGithubAPI(true)}
	>
		<CloudOff class="text-warning h-7 w-7" />
	</button>
{:else}
	<button
		class="btn btn-square btn-ghost h-9 w-9 tooltip tooltip-left"
		data-tip="Firmware up to date - click to check again"
		onclick={() => getGithubAPI(true)}
	>
		<CloudCheck class="h-7 w-7" />
	</button>
{/if}
