"""
Run the self tests of the scripted modules inside of an installed Slicer, without building the extension.

It is easier to use run_tests.py, which finds Slicer and isolates the tests from the settings of the user. This script can also be
used directly:

    Slicer --no-splash --testing --ignore-slicerrc --disable-settings --python-script Testing/run_tests_in_slicer.py [module...]

Without arguments, it runs all the modules that are enabled in Scripted/CMakeLists.txt. The modules that are disabled there are run
only if they are named explicitly.
The exit code is 0 if no test failed. The modules without a test, or whose test could not be run, are displayed as SKIP.
"""
import argparse
import json
import os
import re
import sys
import time
import traceback
import unittest

SCRIPTED_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "Scripted")

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"

# Arguments for macOS (not for Slicer) that run_tests.py adds. Slicer passes them to this script
MACOS_ARGUMENTS = ["-ApplePersistenceIgnoreState", "YES"]


def removeMacOSArguments(arguments):
    """ Get the arguments of the script without the ones for macOS """
    arguments = list(arguments)
    while MACOS_ARGUMENTS[0] in arguments:
        i = arguments.index(MACOS_ARGUMENTS[0])
        del arguments[i:i + len(MACOS_ARGUMENTS)]
    return arguments


def getAllModules():
    """ Names of all the scripted modules in the repository """
    return sorted(name for name in os.listdir(SCRIPTED_DIR) if os.path.isfile(os.path.join(SCRIPTED_DIR, name, name + ".py")))


def getEnabledModules():
    """ Names of the scripted modules that are built in the extension """
    with open(os.path.join(SCRIPTED_DIR, "CMakeLists.txt")) as f:
        text = re.sub(r"#.*", "", f.read())
    return re.search(r"set\(\s*modules\s+([^)]*)\)", text).group(1).split()


def selectModules(names):
    """ Get the modules that have to be run, and the ones that are skipped
    :param names: names written by the user (all the modules if it is empty)
    :return: tuple with a list of names and a list of (name, result, detail, seconds)
    """
    allModules = getAllModules()
    if names:
        unknown = [name for name in names if name not in allModules]
        if unknown:
            raise ValueError("Unknown modules: {}. The modules are: {}".format(", ".join(unknown), ", ".join(allModules)))
        return list(names), []
    enabled = getEnabledModules()
    return [name for name in allModules if name in enabled], \
           [(name, SKIP, "Disabled in Scripted/CMakeLists.txt", 0) for name in allModules if name not in enabled]


def printTable(results):
    """ Print a table with the results
    :param results: list of (name, result, detail, seconds)
    :return: number of modules that failed
    """
    width = max([len(r[0]) for r in results] + [6])
    line = "=" * (width + 60)
    print("\n{}\n{} RESULT  TIME  DETAILS".format(line, "MODULE".ljust(width)))
    for name, result, detail, seconds in results:
        details = detail.split("\n") if detail else [""]
        print("{} {}  {:4.0f}s  {}".format(name.ljust(width), result.ljust(6), seconds, details[0]).rstrip())
        for d in details[1:]:
            print(" " * (width + 16) + d)
    counts = [sum(1 for r in results if r[1] == value) for value in (PASS, FAIL, SKIP)]
    print("{}\n{} passed, {} failed, {} skipped".format(line, *counts))
    sys.stdout.flush()
    return counts[1]


########## Functions that need Slicer
def loadModules(names):
    """ Load the modules of the repository that were not loaded when Slicer started """
    import qt
    import slicer
    factoryManager = slicer.app.moduleManager().factoryManager()
    names = [name for name in ["CIP_"] + names if not factoryManager.isLoaded(name)]
    # The library that is shared by all the modules
    libraryPath = os.path.join(SCRIPTED_DIR, "CIP_")
    if libraryPath not in sys.path:
        sys.path.insert(0, libraryPath)
    for name in names:
        factoryManager.registerModule(qt.QFileInfo(os.path.join(SCRIPTED_DIR, name, name + ".py")))
    factoryManager.loadModules(names)


def runModule(name):
    """ Run the self test of a module
    :return: tuple (result, detail)
    """
    import slicer
    if not hasattr(slicer.modules, name.lower()):
        return FAIL, "The module could not be loaded"
    pythonModule = sys.modules.get(name)
    if pythonModule is None:
        return FAIL, "The python code of the module was not found"
    if not os.path.realpath(pythonModule.__file__).startswith(os.path.realpath(SCRIPTED_DIR) + os.sep):
        return FAIL, "Another version of the module was loaded: {}".format(pythonModule.__file__)
    testClass = getattr(pythonModule, name + "Test", None)
    # CIP_ already ends with the separator
    testClass = testClass or getattr(pythonModule, name.rstrip("_") + "_Test", None)
    if testClass is None:
        return SKIP, "The module does not have a test class"

    # The exceptions that are raised in a callback (a Qt signal or a VTK observer) do not stop the test, but they are errors
    callbackErrors = []
    originalHook = sys.excepthook

    def excepthook(exceptionType, value, tb):
        callbackErrors.append("{}: {}".format(exceptionType.__name__, value))
        originalHook(exceptionType, value, tb)

    sys.excepthook = excepthook
    if slicer.util.mainWindow() is not None:
        # Leave the previous module, as the user does. Otherwise it would react to the volumes of this test
        slicer.util.selectModule("Welcome")
    test = testClass()
    try:
        test.runTest()
        slicer.app.processEvents()
    except unittest.SkipTest as ex:
        return SKIP, str(ex)
    except Exception as ex:
        traceback.print_exc()
        lines = (str(ex).strip() or "(no message)").split("\n")
        # Last line of the code of the module that was being executed
        frames = traceback.extract_tb(ex.__traceback__)
        frame = ([f for f in frames if os.path.realpath(f.filename).startswith(SCRIPTED_DIR)] or frames)[-1]
        return FAIL, "{}: {}\n{}, line {}, in {}".format(type(ex).__name__, lines[0], os.path.basename(frame.filename),
                                                         frame.lineno, frame.name)
    finally:
        sys.excepthook = originalHook
    if callbackErrors:
        return FAIL, "Errors in callbacks:\n" + "\n".join(e.split("\n")[0] for e in callbackErrors)
    skipped = ["Not run: {}".format(reason) for reason in getattr(test, "skipped", [])]
    return PASS, "\n".join(skipped)


def main(arguments):
    parser = argparse.ArgumentParser(prog="run_tests_in_slicer.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("modules", nargs="*", help="names of the modules (all the enabled ones by default)")
    parser.add_argument("--progress-file", help="file where the progress is written (used by run_tests.py)")
    options = parser.parse_args(arguments)
    names, results = selectModules(options.modules)

    def writeProgress(*data):
        if options.progress_file:
            with open(options.progress_file, "a") as f:
                f.write(json.dumps(data) + "\n")

    loadModules(names)
    for name in names:
        print("\n########## {} ##########".format(name))
        sys.stdout.flush()
        writeProgress("start", name)
        start = time.time()
        result, detail = runModule(name)
        results.append((name, result, detail, time.time() - start))
        writeProgress("result", *results[-1])
        sys.stderr.flush()
    if options.progress_file:
        # run_tests.py prints the table
        return 1 if any(r[1] == FAIL for r in results) else 0
    return 1 if printTable(sorted(results)) > 0 else 0


def run():
    """ Run the tests and close Slicer with the right exit code """
    exitCode = 2
    try:
        exitCode = main(removeMacOSArguments(sys.argv[1:]))
    except SystemExit as ex:    # Raised by the arguments parser
        exitCode = ex.code or 0
    except Exception:
        traceback.print_exc()
    sys.stdout.flush()
    sys.stderr.flush()
    # Leave immediately. The regular exit could crash because of the state of the tests, and change the exit code
    os._exit(exitCode)


if __name__ == "__main__":
    # Slicer runs the script in the namespace of its python console, where other modules delete names like "sys" while the tests
    # are running. Import it as a regular module to have its own namespace
    sys.dont_write_bytecode = True
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import run_tests_in_slicer
    run_tests_in_slicer.run()
