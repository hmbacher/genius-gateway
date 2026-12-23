import type { PageLoad } from './$types';

export const load = (async () => {
    return {
        title: 'Radio Survey'
    };
}) satisfies PageLoad;
