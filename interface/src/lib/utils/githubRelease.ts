/** What /rest/github-release answers when the gateway could not get the releases from GitHub. */
export type GithubReleaseFailure = {
	error?: string;
	/** "unreachable" | "rate_limited" | "refused" | "bad_answer" */
	error_code?: string;
	/** rate_limited: Unix time from which GitHub answers again, if GitHub told it */
	retry_at?: number;
};

/**
 * A sentence for the user about a release check that failed.
 *
 * "GitHub cannot be reached" and "GitHub's limit of requests is used up" call for different things -
 * check the internet connection of the gateway, or simply wait - so the gateway tells them apart
 * (error_code) and so does the text.
 */
export function githubFailureText(failure: GithubReleaseFailure): string {
	switch (failure.error_code) {
		case 'rate_limited': {
			const when = failure.retry_at
				? 'after ' +
					new Date(failure.retry_at * 1000).toLocaleTimeString([], {
						hour: '2-digit',
						minute: '2-digit'
					})
				: 'later';
			return `GitHub's limit of requests is used up - try again ${when}`;
		}
		case 'unreachable':
			return 'The gateway cannot reach GitHub - check its internet connection';
		default:
			return failure.error || 'The release check at GitHub failed';
	}
}
