---
icon: tabler/alert-octagon
---

# Release Notes

The release notes of a version are not only read on GitHub. Before a firmware update the gateway shows the **breaking changes** of the chosen release and of every release the update skips, and asks to confirm them (see [Breaking Changes](../setup/system.md#breaking-changes)). It finds them in the release notes - so they have to be written in one fixed way.

## What is a Breaking Change

A change after which something a user has set up **stops working or looks different without their doing**, or which asks for a step by hand: entities that Home Assistant creates anew, a setting that is gone or means something else, an API or a topic that moved, another firmware file to install. A new feature, a new default that harms nothing and the advice to export the configuration first are no breaking changes.

## The Format

Breaking changes are GitHub alerts of the kind **CAUTION** in the section `## Upgrade Notes`:

```markdown
## Upgrade Notes

> [!WARNING]
> **Export your smoke detectors and alarm lines before upgrading.** ...

> [!CAUTION]
> **Smoke detectors and alarm lines are created anew in Home Assistant.** Short text: what changes,
> what is lost, what to do before or after the update.
>
> - one point per line
> - a [link](https://hmbacher.github.io/genius-gateway/) to the details in the docs
```

- **One alert per breaking change.** Each one is shown as a section of its own, which the reader opens.
- **The first line starts with the short form in bold** - a sentence that says what changes. The dialog shows it as the heading of the section, and it is all a reader sees of a section that is closed.
- **CAUTION is used for nothing else.** Advice, hints and changes that break nothing are `[!WARNING]`, `[!IMPORTANT]` or `[!NOTE]`, as before.
- **Short.** At most 2,000 characters per alert and eight alerts per release are taken over; the details belong in the docs, linked from the alert.
- **Plain Markdown.** The dialog shows paragraphs, lists, **bold**, *italics*, `code` and links. Everything else - tables, pictures, HTML - is shown as text.
- **Not in the release of the next version again.** An update over several versions shows the alerts of all of them, one release after the other.

Release notes that are published are not changed afterwards for this: v1.4.0 carries two such alerts, the other releases up to v1.7.0 none.

## How the Gateway Reads Them

| Where | What |
|---|---|
| `GitHubReleaseService::breakingChanges()` | Takes every quote whose first line is `> [!CAUTION]` out of the body of a release: the text without the quote marks |
| `GET /rest/github-release?all=true` | Lists them per release as `breaking` (see [HTTP API](../api/http-api.md)) |
| Web interface | An icon next to each release that has some; the dialog before an update from the GitHub Firmware Manager or the update button of the header collects those of all releases after the installed one up to the chosen one. Pre-releases in between do not count |
| Home Assistant | The update entity names the versions in its `release_summary`: Home Assistant installs without a further question |

GitHub hands out the 30 newest releases. An update that skips more than that shows the breaking changes of those 30 only.
