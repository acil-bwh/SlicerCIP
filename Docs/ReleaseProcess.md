# Branches and releases

## Decision

- **`develop` is the only line of development.** It feeds Slicer Preview.
- **`5.12` feeds Slicer 5.12 (Stable).** It only moves forward to commits of `develop` that were validated. Nobody commits to it directly.
- **Every release is a tag** on `5.12`: `v5.12-1`, `v5.12-2`, and so on.

There is no separate copy of the code for 5.12, so nothing has to be backported.

## Why

The [Extensions Index](https://github.com/Slicer/ExtensionsIndex) has one branch per Slicer version (`main` for Preview, `5.12` for Stable). Each has a file `Chest_Imaging_Platform.json`, whose `scm_revision` says what to build: a branch, a tag or a hash. Slicer rebuilds and publishes both every day.

Until now both files said `develop`. So any commit pushed to `develop` that compiled reached the users of the stable Slicer the next day, without a test gate. For an extension that reports measurements, that is the main risk to remove.

| Option | For | Against |
|---|---|---|
| `develop` feeds both (until now) | Nothing to maintain. Most extensions do this. | A changed measurement reaches stable users the next day, unannounced. |
| **`develop`, plus `5.12` that only moves forward** | A release is a deliberate step. Tags say what was published. No backports. | One extra step per release, and one index change per Slicer version. |
| `develop` and an independent `5.12` | Useful if the Slicer APIs diverge. | Every fix is made twice. The project does not have enough activity for it. |
| A tag or a hash in the index | Exact. | An index pull request per release. Slicer discourages it. |

Let `5.12` diverge only if `develop` has to drop something that Slicer 5.12 needs, such as Qt 5.15.

## First release for Slicer 5.12

Pushing `develop` is what publishes, so the order matters. State on 2026-12-28: steps 1 and 2 are done, and step 3 waits for the Slicer maintainers.

1. **Done. Push the work branch** `slicer-5.12-migration`. Slicer does not build it, so nothing is published. Review it there.
2. **Done. Create `5.12` at the same commit as `develop`.** Both have the Qt 6 corrections of pull request 46 and the CMake project name that the index asks for (`a2b64d5`), so there is no difference between them. They do not build yet: the configuration stops at the second `find_package(Slicer)` of `CIP_CalciumScoring`, which the work branch removes. So stable users keep what they have now.
3. **Open, not merged. A pull request in `Slicer/ExtensionsIndex` against its branch `5.12`** ([number 2483](https://github.com/Slicer/ExtensionsIndex/pull/2483)) that changes `"scm_revision": "develop"` to `"5.12"`. Its automatic checks need two things:
   - The GitHub topic `3d-slicer-extension` in this repository. Added. Only the account that owns the repository, `acil-bwh`, can edit the topics.
   - A CMake project called `Chest_Imaging_Platform`. Done in `develop`, in `5.12` and in the work branch.
4. **When the index pull request is merged, and not before, merge the work branch into `develop`** with a merge commit, not with a squash or a rebase. The next day, [CDash](https://slicer.cdash.org/index.php?project=SlicerPreview) shows the first complete build for Preview on Linux, macOS and Windows.
5. **Validate** the published Preview package with the pending items of [Validation.md](Validation.md), in particular the command-line programs and real CTs.
6. **Release:** move `5.12` forward, tag it and update the changelog.

The Preview build on Windows needs a correction in the Chest Imaging Platform first: `cipGeometryTopologyData.cxx` does not compile with Qt 6 ([pull request 6](https://github.com/Slicer/ChestImagingPlatform/pull/6) of the Slicer fork). Slicer 5.12 uses Qt 5 and is not affected.

If a local build of Slicer 5.12 is available, build and test the package before step 4.

## Later releases

```bash
git switch 5.12
```

```bash
git merge --ff-only develop
```

```bash
git tag -a v5.12-2 -m "SlicerCIP for Slicer 5.12, release 2"
```

```bash
git push origin 5.12 v5.12-2
```

Before that:

- The self tests pass (see [DeveloperGuide.md](DeveloperGuide.md)).
- [CHANGELOG.md](../CHANGELOG.md) lists every change of a reported number, with how to correct old values.
- The Preview package was built and tried.

When Slicer publishes a new stable version, its index branch starts as a copy of `main`, so it says `develop` again. Create the branch for the new version and repeat step 3.

## The Chest Imaging Platform is pinned

The command-line programs come from another repository. `SuperBuild/External_CIP.cmake` used to follow its `develop` branch, so a package could change without any commit here. It is now fixed to a commit. To move it, follow the comment in that file: try the new version, compare the results, and record which ones changed.

## Existing branches

Nothing was deleted or tagged. This is the recommendation; the owner decides.

| Branch | Content | Recommendation |
|---|---|---|
| `develop` | Main line | Keep. Do not rename it: the index and old links use it. |
| `4.5` | 2016 | **Keep.** Most of the old published packages load their icon from it. |
| `project-week2026` | Rib analysis (integrated), LesionRads and Sybil (deferred) | Keep until the deferred modules are decided. |
| `RECIST` | `CIP_LesionProgress`, Python 2, never merged | Tag as `archive/RECIST`. It needs a rewrite, not a merge. |
| `4.10`, `4.6.2` | Few commits of their own, already in `develop` or obsolete | Tag as `archive/<name>`, then delete. |
| `Slicer-CIP`, `cip_python_integration` | Old build experiments | Tag as `archive/<name>`, then delete. |
| `4.6.0`, `fix-import`, `master-DEPRECATED` | Nothing that is not in `develop` | Delete. |

Do not create a branch called `master`. Old links to `master` work because GitHub redirects them to `develop`, and a new branch with that name would break them.

## Open pull requests

| Pull request | Recommendation |
|---|---|
| [SlicerCIP 46](https://github.com/acil-bwh/SlicerCIP/pull/46), Qt 6 compatibility | Merged into `develop` on 2026-12-28 (`21adabf`). The work branch has the same commit, so it does not need a rebase. This did not publish anything: `develop` still does not build, because the correction of the build is in the work branch. |
| [SlicerCIP 24](https://github.com/acil-bwh/SlicerCIP/pull/24), Agatston score per slice (2018) | Do not merge as it is: it changes the scores and is written for Python 2. Useful for the decision in [KnownIssues.md](KnownIssues.md). |
| [SlicerCIP 36](https://github.com/acil-bwh/SlicerCIP/pull/36), disable CIP_LesionModel (2022) | Close. The module works again. |
| [SlicerCIP 23](https://github.com/acil-bwh/SlicerCIP/pull/23), NRRD writer (2018) | Close. Obsolete. |
| [Chest Imaging Platform 6](https://github.com/Slicer/ChestImagingPlatform/pull/6), Qt 6 on Windows | Needed for Preview on Windows. |
| [Chest Imaging Platform 3](https://github.com/Slicer/ChestImagingPlatform/pull/3), pending changes of the original repository | Compare the numeric results first: it changes filters. |
