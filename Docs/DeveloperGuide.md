# Developer guide

## Try the Python modules without a build

The scripted modules run from the source tree in an installed Slicer 5.12.

1. Open **Edit → Application Settings → Modules**.
2. Add the folders of `Scripted/` that you need to **Additional module paths**. `Scripted/CIP_` is always needed.
3. Restart Slicer.

The command-line programs of the Chest Imaging Platform are not included in this way. The functions that need them are disabled or say what is missing: automatic lung label map, NLM filter, lobe segmentation and nodule segmentation.

## Run the tests

```bash
Testing/run_tests.sh
```

It finds Slicer and runs the self test of every enabled module, with synthetic data. It does not need the network, and it does not touch your settings or your reports. Useful variants:

```bash
Testing/run_tests.sh CIP_PAARatio CIP_AVRatio
```

```bash
Testing/run_tests.sh --slicer /path/to/Slicer --no-main-window
```

Without the main window, some tests are reported as not run. The exit code is 0 if no test failed. On Windows, use `python Testing\run_tests.py`.

The C++ modules have tests in `Loadable/*/Testing/Python`. They need a build, and run with `ctest`.

## Build the extension

You need a build of Slicer 5.12, with the same compiler, and CMake 3.28 or later. See the [Slicer build instructions](https://slicer.readthedocs.io/en/5.12/developer_guide/build_instructions/index.html). Qt is needed to build Slicer.

```bash
cmake -S SlicerCIP -B SlicerCIP-build -DCMAKE_BUILD_TYPE:STRING=Release -DSlicer_DIR:PATH=/path/to/Slicer-build
```

```bash
cmake --build SlicerCIP-build --config Release --parallel
```

This downloads and builds the Chest Imaging Platform, and then the modules in `SlicerCIP-build/inner-build`. Do not set `CMAKE_CXX_STANDARD`: Slicer decides it.

```bash
ctest --test-dir SlicerCIP-build/inner-build -C Release --output-on-failure
```

```bash
cmake --build SlicerCIP-build/inner-build --config Release --target package
```

On Windows, use a short path for the build folder, such as `C:\D\CIP`.

To try another version of the Chest Imaging Platform, add `-DChest_Imaging_Platform_CIP_GIT_TAG:STRING=<hash>`. Read the comment in `SuperBuild/External_CIP.cmake` before you change it in the repository.

## Structure

| Folder | Content |
|---|---|
| `Scripted/CIP_/CIP/logic` | Shared code without a panel: scene helpers, rulers, geometry XML, lung splitter |
| `Scripted/CIP_/CIP/ui` | Shared panels: reports, MIP viewer, filters, Segment Editor, PDF |
| `Scripted/CIP_*` | One folder per module |
| `Loadable/` | C++ modules |
| `SuperBuild/` | Build of the Chest Imaging Platform |
| `Testing/` | Test runner |

Main helpers. `Scripted/CIP_/CIP_.py` has an example of each one in its tests.

| Helper | Use it for |
|---|---|
| `VolumeRulers` | Rulers that belong to a volume and a role. Never look for them by name. |
| `CaseReportsWidget` | Saving results. `insertRow` raises `CaseReportsStorageError` if nothing was saved. |
| `LabelmapSegmentEditor` | Editing a CIP label map with the Segment Editor, with explicit label values |
| `PreProcessingWidget` | Filters and lung label map. **Use the volume that it returns**: the CT is not modified. |
| `SlicerUtil.runCLI` | Command-line programs, with an error that the user can understand |

## Rules for changes

**Numbers**

- A commit that can change a reported number has the prefix `BUG(results):`, or `ENH(results):` if it is a new definition, and nothing else in it. Its message says who is affected, the old and new behaviour, and the test.
- Add it to the first section of the [changelog](../CHANGELOG.md), with how to correct old values.
- Do not change a definition to make it "standard" without a decision of the scientific owners. See [Known issues](KnownIssues.md).

**Code**

- It has to work with Qt 5.15 and Qt 6: `idClicked` and not `buttonClicked(int)`, `currentTextChanged` and not `currentIndexChanged(str)`.
- Keep the node or its ID, or a node reference. Display names can be repeated and changed by the user.
- Never modify or delete data of the user. Write results in new nodes.
- Remove observers and temporary nodes in `cleanup`, and support closing the scene and reloading the module.
- List every file that is used at run time in the `CMakeLists.txt` of the module. Otherwise it works from the source tree and fails when it is installed.

**Tests**

- Each module has a class `<Module>Test`, with synthetic data and expected values calculated by hand.
- No patient data in the repository, not even anonymized.

Commit prefixes: `BUG`, `COMP`, `DOC`, `ENH`, `MAINT`, `STYLE`, `TEST`.

## Add a module

1. Copy the structure of a small one, such as `Scripted/CIP_MIPViewer`.
2. Add it to `Scripted/CMakeLists.txt`.
3. Add a test, a row in the [README](../README.md) and one in [ModuleStatus.md](ModuleStatus.md).
