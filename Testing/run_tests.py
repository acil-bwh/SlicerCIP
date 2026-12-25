#!/usr/bin/env python3
"""
Find Slicer and run the self tests of the scripted modules (see run_tests_in_slicer.py). The extension does not have to be built.

    python3 Testing/run_tests.py                                  All the enabled modules
    python3 Testing/run_tests.py CIP_ CIP_PAARatio                Only these modules
    python3 Testing/run_tests.py --slicer /path/to/Slicer

Slicer is searched in the --slicer argument, the SLICER_EXECUTABLE environment variable, and the usual installation folders.
The settings, the other extensions and the results databases of the user are not used.
If Slicer crashes or a module does not finish in time, that module fails and the tests go on with the next one. If Slicer finishes
before any test starts (ex: it crashes when the modules are loaded), each module is run in its own Slicer.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

TESTING_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, TESTING_DIR)
sys.dont_write_bytecode = True
import run_tests_in_slicer as runner

START_TIME = 60     # Seconds to start Slicer and load the modules


def findSlicer(path=None):
    """ Get the path of the Slicer executable, or None if it is not found """
    candidates = [path or os.environ.get("SLICER_EXECUTABLE")]
    if not candidates[0]:
        candidates = ["/Applications/Slicer.app"] + sorted(glob.glob("/Applications/Slicer*.app"), reverse=True)
        candidates += sorted(glob.glob(os.path.expanduser("~/Slicer*/Slicer")) + glob.glob("/opt/Slicer*/Slicer"), reverse=True)
        candidates += sorted(glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", "C:\\"), "slicer.org", "Slicer*", "Slicer.exe"))
                             + glob.glob("C:\\Program Files\\Slicer*\\Slicer.exe"), reverse=True)
        candidates.append(shutil.which("Slicer"))
    for candidate in candidates:
        if candidate and candidate.rstrip("/").endswith(".app"):
            candidate = os.path.join(candidate, "Contents", "MacOS", "Slicer")
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def runSlicer(slicer, modules, progressFile, options):
    """ Run the tests in one Slicer process
    :return: text that explains why Slicer did not finish, or None
    """
    command = [slicer]
    if sys.platform == "darwin":
        # After a crash, macOS asks if the windows have to be opened again, and Slicer waits for the answer
        command += runner.MACOS_ARGUMENTS
    command += ["--no-splash", "--testing", "--ignore-slicerrc", "--disable-settings"]
    if options.no_main_window:
        command.append("--no-main-window")
    # The modules are loaded by the script. In testing mode, Slicer does not start if any of the modules in this path cannot be loaded
    command += ["--additional-module-paths", os.path.join(runner.SCRIPTED_DIR, "CIP_")]
    command += ["--python-script", os.path.join(TESTING_DIR, "run_tests_in_slicer.py"), "--progress-file", progressFile] + modules
    environment = dict((key, value) for key, value in os.environ.items() if key not in ("PYTHONPATH", "PYTHONHOME"))
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    process = subprocess.Popen(command, env=environment)
    # The time limit is for each module, so it starts again every time that there is some progress
    size, limit = 0, time.time() + options.timeout + START_TIME
    try:
        while process.poll() is None:
            time.sleep(0.2)
            if os.path.getsize(progressFile) != size:
                size, limit = os.path.getsize(progressFile), time.time() + options.timeout
            elif time.time() > limit:
                return "It did not finish in time"
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    return None if process.returncode in (0, 1) else "Slicer finished with the exit code {}".format(process.returncode)


def runModules(slicer, modules, progressFile, options):
    """ Run the tests of several modules, starting Slicer again when it does not finish
    :return: list of (name, result, detail, seconds)
    """
    pending, results = list(modules), []
    while pending:
        open(progressFile, "w").close()
        error = runSlicer(slicer, pending, progressFile, options)
        started, isProgress = None, False
        with open(progressFile) as f:
            for line in f:
                data = json.loads(line)
                isProgress = True
                if data[0] == "start":
                    started = data[1]
                else:
                    results.append(tuple(data[1:]))
                    pending.remove(data[1])
                    started = None
        if not pending:
            break
        if started is None and not isProgress and len(pending) > 1:
            # No test was started. Check if the cause is one of the modules, or Slicer cannot run even the library
            print("Slicer finished before the first test ({}). Each module will be run separately".format(error or "no error"))
            sys.stdout.flush()
            runSlicer(slicer, ["CIP_"], progressFile, options)
            if os.path.getsize(progressFile) == 0:
                return results + [(name, runner.FAIL, error or "Slicer finished before the first test", 0) for name in pending]
            for name in pending:
                results += runModules(slicer, [name], progressFile, options)
            break
        if started is not None or not isProgress:
            name = started or pending[0]
            results.append((name, runner.FAIL, error or "Slicer finished before the end of the test", 0))
            pending.remove(name)
        # Otherwise Slicer finished between two tests. Go on with the next one
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("modules", nargs="*", help="names of the modules (all the enabled ones by default)")
    parser.add_argument("--slicer", help="path of Slicer")
    parser.add_argument("--timeout", type=int, default=180, help="maximum seconds for each module (default: 180)")
    parser.add_argument("--no-main-window", action="store_true", help="run without the main window. Some tests will be skipped")
    options = parser.parse_args()

    slicer = findSlicer(options.slicer)
    if slicer is None:
        print("Slicer was not found. Use --slicer or the SLICER_EXECUTABLE environment variable", file=sys.stderr)
        return 2
    try:
        pending, results = runner.selectModules(options.modules)
    except ValueError as ex:
        print(ex, file=sys.stderr)
        return 2

    folder = tempfile.mkdtemp(prefix="SlicerCIPTests")
    try:
        results += runModules(slicer, pending, os.path.join(folder, "progress.txt"), options)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return 1 if runner.printTable(sorted(results)) > 0 else 0


if __name__ == "__main__":
    sys.exit(main())
