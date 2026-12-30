---
name: huckleberry-api-thread
description: Use when a huckleberry-homeassistant task needs a change in the py-huckleberry-api library, schema, release, or PyPI dependency. Launches a dedicated thread in the py-huckleberry-api project instead of editing the API package from the Home Assistant checkout.
---

# Huckleberry API thread handoff

Firebase schema changes, API behavior, releases, and PyPI publishing belong to the `py-huckleberry-api` project. When a Home Assistant task needs an API change, spawn a top-level thread in that project and let it own the API work.

Do not edit the API repository or create an API PR from the Home Assistant thread unless the user explicitly asks you to.

## 1. Resolve the API project and check for duplicates

Code Mode calls are fresh programs, so project lookup, duplicate checks, guards, and launch must happen in the same call. Do not carry variables between separate Code Mode calls.

Use the T3 tools (`t3_project_list`, `t3_thread_list`, `t3_thread_launch`) from the available `t3-code-*` Code Mode namespace. Run `search({ query: "t3_thread_launch" })` first to get the exact `tools["t3-code-..."]` path. Find the project titled `py-huckleberry-api` instead of inheriting the current Home Assistant project. If the title match misses, page through `nextCursor` and fall back to matching the project repository remote or workspace root for `py-huckleberry-api`.

Check `t3_thread_list` with `projectId: apiProject.id` and a topic filter for an existing thread on the same change. Omitting `projectId` searches only the current Home Assistant project. Also check open API PRs with `gh pr list -R Woyken/py-huckleberry-api --state open`. Reuse existing work instead of spawning a parallel thread.

If the project is missing or T3 project tools are unavailable, tell the user and ask whether to edit the API checkout directly.

## 2. Write a complete handoff

The new thread starts with no history. Include:

- Goal and why the Home Assistant side needs it, with the issue or PR link.
- Relevant schema evidence: exact fields, observed values, app version checks, and affected read/write paths.
- Required code, comments next to changed fields, tests, and the API repo newsfragment in `newsfragments/+<slug>.<type>.md`. Use `bugfix` for a patch fix, `feature` for a compatible feature, or `misc` for docs and chores.
- Whether a release is required. If yes, ask the thread to merge the fix PR, cut the release PR with the version bump in `pyproject.toml` and `uv.lock` plus the towncrier changelog build, merge it, publish the GitHub release, and verify the package on PyPI.
- Scope limits. For example: "Do not touch the Home Assistant repo or reply to the issue; report the PRs, release, and PyPI status back."
- A concrete report-back contract: fix PR URL and SHA, release PR URL and SHA, GitHub release URL, PyPI version confirmation, and blockers.

## 3. Launch in the API project

Use a worktree from `origin/main` so the API project's existing checkout state does not leak into the task. Omit `runtimeMode` so the child inherits the current thread's mode; a child cannot exceed the caller's mode. If the current thread lacks permission to merge or release, tell the user instead of trying to escalate. Release permission comes from what the user told you, not from setting a runtime mode.

```js
// Run this whole block in one Code Mode call.
const t3 = tools["t3-code-<instance>"]; // path from search({ query: "t3_thread_launch" })
let cursor;
let apiProject;
do {
  const page = await t3.t3_project_list({ limit: 100, cursor });
  apiProject = page.projects.find(
    (project) =>
      project.title === "py-huckleberry-api" ||
      project.repositoryIdentity?.canonicalKey?.toLowerCase().includes("py-huckleberry-api") ||
      project.repositoryIdentity?.locator?.remoteUrl
        ?.toLowerCase()
        .replace(/\.git$/, "")
        .endsWith("/py-huckleberry-api") ||
      project.workspaceRoot?.endsWith("/py-huckleberry-api"),
  );
  cursor = page.nextCursor ?? undefined;
} while (!apiProject && cursor);
if (!apiProject) {
  throw new Error("py-huckleberry-api project not found; ask the user before editing it directly");
}
const topic = "<short issue or change title>";
let threadCursor;
const matches = [];
do {
  const page = await t3.t3_thread_list({
    projectId: apiProject.id,
    titleContains: topic,
    limit: 50,
    cursor: threadCursor,
  });
  matches.push(...page.threads);
  threadCursor = page.nextCursor ?? undefined;
} while (threadCursor);
if (matches.length) {
  return { existingThreads: matches }; // report these instead of launching another
}
const handoffMessage = `...complete handoff from section 2...`;
const launched = await t3.t3_thread_launch({
  projectId: apiProject.id,
  title: "Fix <thing> in py-huckleberry-api",
  message: handoffMessage,
  notifyOnCompletion: true,
  workspaceStrategy: {
    type: "worktree",
    baseRef: "origin/main",
    startFromOrigin: true,
  },
});
if (launched.projectId !== apiProject.id) {
  throw new Error(`API thread landed in project ${launched.projectId}, expected ${apiProject.id}`);
}
return launched;
```

Report `launched.link` to the user. The API thread owns any API PR; do not also watch that PR from the Home Assistant thread.

`notifyOnCompletion` is best effort and only wakes you after the first run ends, which can happen before merge, release, or PyPI publish. If the launch notice never arrives, do not assume the thread failed; use `t3_thread_read` or `t3_thread_wait`, or tell the user how to resume it. When woken, read the thread with `t3_thread_read`. If the report-back is incomplete, send a follow-up with `t3_thread_send`, wait with `t3_thread_wait`, then read with `t3_thread_read` again. There is no completion notification for follow-up sends, so repeat that wait and read until the run reports back. Start section 4 only after the reported release exists on PyPI.

## 4. Resume the Home Assistant work

After the API release is live on PyPI:

1. Bump the pinned `huckleberry-api` version in both `pyproject.toml` and `custom_components/huckleberry/manifest.json`.
2. Run `uv lock` and verify with `uv lock --check`.
3. Add the Home Assistant `changelog.d/<PR-number>.<type>.md` fragment and test the integration change.
4. Release the integration when requested, following `RELEASE.md`.
5. Reply to the original issue or PR when one exists and the user asked for a public reply.
