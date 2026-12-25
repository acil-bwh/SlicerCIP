import csv
import logging
import os
import shutil
import sqlite3
import tempfile
import unittest.mock
import warnings

import numpy as np
import qt
import SimpleITK as sitk
import slicer
import vtk
from slicer.ScriptedLoadableModule import *

from CIP.logic import Util, VolumeRulers
from CIP.logic.lung_splitter import LungSplitter
from CIP.logic.rulers import LegacyRulersImporter
from CIP.logic.SlicerUtil import SlicerUtil, CLINotAvailableError, CLIExecutionError
from CIP.logic.geometry_topology_data import GeometryTopologyData, Point, BoundingBox
from CIP.ui import CaseReportsWidget, CaseReportsLogic, CaseReportsStorageError, PdfReporter, MIPViewerWidget, LabelmapSegmentEditor, \
    PreProcessingWidget, PreProcessingLogic


#
# CIP_
#
class CIP_(ScriptedLoadableModule):
    """ Hidden module that works as a container for the CIP python library, which is shared by all the CIP modules """
    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "CIP_"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = []
        self.parent.contributors = ["Jorge Onieva", "Applied Chest Imaging Laboratory", "Brigham and Women's Hospital"]
        self.parent.helpText = "Python library shared by the Chest Imaging Platform modules"
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText
        self.parent.hidden = True
        # Identify the rulers of the scenes that were saved with old versions of the modules
        self.legacyRulersImporter = LegacyRulersImporter(slicer.mrmlScene)


#
# CIP_Widget
#
class CIP_Widget(ScriptedLoadableModuleWidget):
    """ The module is hidden, so there is nothing to display apart from the developer tools """
    pass


#
# CIP_Test
#
class CIP_Test(ScriptedLoadableModuleTest):
    """ Self test of the CIP python library. It uses synthetic data only """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.skipped = []   # Tests that could not be run, and the reason. It is displayed by Testing/run_tests_in_slicer.py

    def _skip(self, reason):
        self.skipped.append(reason)
        logging.warning("Test skipped: {}".format(reason))

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp(prefix="CIP_Test")
        SlicerUtil.setSettingsDataFolderOverride(os.path.join(self.folder, "data"))

    def tearDown(self):
        SlicerUtil.setSettingsDataFolderOverride(None)
        shutil.rmtree(self.folder, ignore_errors=True)

    ########## Data folder
    def test_dataFolder(self):
        """ The data folder is created on demand and belongs to the user, not to the application """
        folder = SlicerUtil.getSettingsDataFolder("MyModule")
        self.assertEqual(folder, os.path.join(self.folder, "data", "MyModule"))
        self.assertTrue(os.path.isdir(folder))
        self.assertTrue(SlicerUtil.isFolderWritable(folder))
        self.assertEqual(SlicerUtil.modulesDbPath(), os.path.join(self.folder, "data", "CIP.db"))
        SlicerUtil.setSettingsDataFolderOverride(None)
        home = os.path.realpath(slicer.app.slicerHome)
        self.assertFalse(os.path.realpath(SlicerUtil.getSettingsDataRootFolder()).startswith(home))
        # The tests never look for the data that the user saved with previous versions
        self.assertEqual(SlicerUtil.getLegacySettingsDataFolders(), [])

    def test_dataFolderNotWritable(self):
        """ When the folder cannot be created the panel works, the user is told, and saving raises an error """
        blocker = os.path.join(self.folder, "file")
        with open(blocker, "w") as f:
            f.write("This is a file, so no folder can be created inside")
        SlicerUtil.setSettingsDataFolderOverride(blocker)
        widget = CaseReportsWidget("MyModule", {"caseId": "Case"})
        widget.setup()
        self.assertIsNotNone(widget.logic.storageError)
        self.assertIn("cannot be saved", widget.storageWarningLabel.text)
        with self.assertRaises(CaseReportsStorageError):
            widget.insertRow(caseId="a")
        self.assertEqual(widget.logic.tableNode.GetNumberOfRows(), 0)
        # The error raised by a module that does not handle it is displayed by the widget
        widget.addObservable(widget.EVENT_SAVE_BUTTON_CLICKED, lambda: widget.insertRow(caseId="a"))
        widget.onSave()
        widget.cleanup()

    def test_copyLegacyDatabases(self):
        """ The databases of previous versions are copied once. The originals are not modified """
        old, new = os.path.join(self.folder, "old"), os.path.join(self.folder, "new")
        os.makedirs(old)
        os.makedirs(new)
        for name in ("CIP.db", "CIP_AVRatio.db", "notes.txt"):
            with open(os.path.join(old, name), "w") as f:
                f.write("old " + name)
        copied = SlicerUtil.copyLegacyDatabases(old, new)
        self.assertEqual([os.path.basename(f) for f in copied], ["CIP.db", "CIP_AVRatio.db"])
        self.assertEqual(sorted(os.listdir(new)), ["CIP.db", "CIP_AVRatio.db"])
        self.assertEqual(sorted(os.listdir(old)), ["CIP.db", "CIP_AVRatio.db", "notes.txt"])
        with open(os.path.join(new, "CIP.db"), "w") as f:
            f.write("new")
        self.assertEqual(SlicerUtil.copyLegacyDatabases(old, new), [])
        with open(os.path.join(new, "CIP.db")) as f:
            self.assertEqual(f.read(), "new")
        self.assertEqual(SlicerUtil.copyLegacyDatabases(os.path.join(self.folder, "missing"), new), [])

    def test_legacyDataFolders(self):
        """ The databases of the old folders are copied the first time that the data folder is used, and only that time """
        old, older = os.path.join(self.folder, "old"), os.path.join(self.folder, "older")
        for folder in (old, older):
            os.makedirs(folder)
            with open(os.path.join(folder, "CIP.db"), "w") as f:
                f.write(folder)
        with unittest.mock.patch.object(SlicerUtil, "getLegacySettingsDataFolders", return_value=[old, older]):
            db = SlicerUtil.modulesDbPath()
            with open(db) as f:
                self.assertEqual(f.read(), old)     # The most recent one has priority
            os.remove(db)
            self.assertEqual(SlicerUtil.modulesDbPath(), db)
            self.assertFalse(os.path.exists(db))

    def test_resultsDirectory(self):
        """ A default folder stored in the settings by a previous version is replaced. A folder chosen by the user is not """
        module, setting = "CIP_Test", "SaveResultsDirectory"
        default = os.path.join(self.folder, "data", module, "results")
        old = os.path.join(self.folder, "Slicer.app", "Contents", "slicer.org", "CIP", module, "results")
        os.makedirs(old)
        chosen = os.path.join(self.folder, "CIP", module, "results")
        key = module + "/" + setting
        try:
            slicer.app.settings().remove(key)
            self.assertEqual(SlicerUtil.getResultsDirectory(module), (default, None))
            self.assertEqual(SlicerUtil.getResultsDirectory(module), (default, None))
            SlicerUtil.setSetting(module, setting, chosen)
            self.assertEqual(SlicerUtil.getResultsDirectory(module), (chosen, None))
            # Old folder without any file: there is nothing to tell to the user
            SlicerUtil.setSetting(module, setting, old)
            self.assertEqual(SlicerUtil.getResultsDirectory(module), (default, None))
            self.assertEqual(slicer.app.settings().value(key), default)
            # The files are not copied nor removed, and the user is told only once
            with open(os.path.join(old, "case.xml"), "w") as f:
                f.write("old")
            SlicerUtil.setSetting(module, setting, old)
            self.assertEqual(SlicerUtil.getResultsDirectory(module), (default, old))
            self.assertEqual(SlicerUtil.getResultsDirectory(module), (default, None))
            self.assertEqual(os.listdir(old), ["case.xml"])
            # Path written in Windows
            SlicerUtil.setSetting(module, setting, "C:\\Slicer 4.10\\NA-MIC\\CIP\\CIP_Test\\results")
            self.assertEqual(SlicerUtil.getResultsDirectory(module), (default, None))
        finally:
            slicer.app.settings().remove(key)

    ########## Results database
    def _createOldDatabase(self, filePath, tableName, columns, rows):
        """ Write a database as previous versions of SlicerCIP did, with Slicer's SQLite storage node """
        tableNode = slicer.vtkMRMLTableNode()
        for i, name in enumerate(columns):
            column = tableNode.AddColumn()
            column.SetName(name)
        for row in rows:
            index = tableNode.AddEmptyRow()
            for i, value in enumerate(row):
                tableNode.SetCellText(index, i, value)
        storageNode = slicer.vtkMRMLTableSQLiteStorageNode()
        storageNode.SetFileName(filePath)
        storageNode.SetTableName(tableName)
        self.assertEqual(storageNode.WriteData(tableNode), 1)

    @staticmethod
    def _query(filePath, sql):
        connection = sqlite3.connect(filePath)
        try:
            return connection.execute(sql).fetchall()
        finally:
            connection.close()

    def test_reportsInsertAndReload(self):
        """ Any text can be stored, keys and descriptions are accepted, and the rows are there in the next session """
        db = SlicerUtil.modulesDbPath()
        columns = {"caseId": "Case Id", "value": "Value (mm)"}
        logic = CaseReportsLogic("MyModule", columns)
        self.assertIsNone(logic.storageError)
        self.assertEqual(columns, {"caseId": "Case Id", "value": "Value (mm)"})     # The parameter is not modified
        self.assertFalse(os.path.exists(db))    # Nothing is written until there is something to save
        case = "O'Neil \"x\"; DROP TABLE MyModule; -- \u00f1"
        self.assertEqual(logic.insertRow(caseId=case, value=np.float64(1.5)), 0)
        self.assertEqual(logic.insertRow(**{"Case Id": "b", "Value (mm)": None}), 0)
        self.assertEqual(logic.insertRow(caseId="c", unknown=1), 1)
        for l in (logic, CaseReportsLogic("MyModule", columns)):
            self.assertEqual(l.tableNode.GetNumberOfRows(), 3)
            names = [l.tableNode.GetTable().GetColumnName(i) for i in range(l.tableNode.GetNumberOfColumns())]
            self.assertEqual(names, ["Case Id", "Value (mm)", "Timestamp", "AdditionalComments"])
            self.assertEqual([l.tableNode.GetCellText(i, 0) for i in range(3)], [case, "b", "c"])
            self.assertEqual([l.tableNode.GetCellText(i, 1) for i in range(3)], ["1.5", "", ""])
            self.assertRegex(l.tableNode.GetCellText(0, 2), r"^\d{4}/\d\d/\d\d \d\d:\d\d:\d\d$")
            self.assertEqual(l.getLastRow()["caseId"], "c")
            self.assertEqual(l.findLastMatchRow("caseId", case)[1], "1.5")
            self.assertEqual(l.findLastMatchRow("Case Id", "b")[0], "b")
            self.assertIsNone(l.findLastMatchRow("caseId", "z"))
        self.assertFalse(os.path.exists(logic.backupFilePath))
        # The nodes are internal
        self.assertTrue(logic.tableNode.GetHideFromEditors())
        self.assertFalse(logic.tableNode.GetSaveWithScene())
        # The table is available after closing the scene
        slicer.mrmlScene.Clear(0)
        logic.refresh()
        self.assertEqual(logic.tableNode.GetNumberOfRows(), 3)
        self.assertEqual(logic.tableNode.GetScene(), slicer.mrmlScene)

    def test_reportsTransaction(self):
        """ When several rows are saved together and one of them fails, none of them is stored """
        logic = CaseReportsLogic("MyModule", {"caseId": "caseId"})
        self.assertEqual(logic.insertRows([{"caseId": "a"}, {"caseId": "b"}]), 0)
        connection = sqlite3.connect(logic.dbFilePath)
        connection.execute("CREATE TRIGGER t BEFORE INSERT ON MyModule WHEN NEW.caseId = 'bad' "
                           "BEGIN SELECT RAISE(ABORT, 'rejected'); END")
        connection.close()
        with self.assertRaises(CaseReportsStorageError):
            logic.insertRows([{"caseId": "c"}, {"caseId": "bad"}])
        self.assertEqual(self._query(logic.dbFilePath, "SELECT caseId FROM MyModule"), [("a",), ("b",)])
        self.assertEqual(logic.tableNode.GetNumberOfRows(), 2)

    def test_reportsOldDatabase(self):
        """ A database written by a previous version is read, and its columns are matched by name when the module has
        new columns or it does not have some of the old ones. No stored value moves to another column """
        db = SlicerUtil.modulesDbPath()
        self._createOldDatabase(db, "MyModule", ["caseId", "removed", "value", "Timestamp", "AdditionalComments"],
                                [["a", "r1", "1", "2015/01/01 10:00:00", "first"], ["b", "r2", "2", "2015/01/02 10:00:00", ""]])
        self._createOldDatabase(db, "Other", ["caseId", "Timestamp", "AdditionalComments"], [["o", "2015/01/03 10:00:00", ""]])
        # Exactly the same columns: nothing but the new row changes
        logic = CaseReportsLogic("Other", {"caseId": "caseId"})
        logic.insertRow(caseId="p")
        self.assertEqual(self._query(db, "SELECT caseId FROM Other"), [("o",), ("p",)])
        self.assertFalse(os.path.exists(logic.backupFilePath))

        # "added" is new, "removed" does not exist any more
        logic = CaseReportsLogic("MyModule", {"caseId": "Case Id", "added": "New", "value": "Value"})
        self.assertEqual(logic.extraColumnKeys, ["removed"])
        self.assertEqual([logic.tableNode.GetCellText(0, i) for i in range(5)], ["a", "", "1", "2015/01/01 10:00:00", "first"])
        self.assertFalse(os.path.exists(logic.backupFilePath))      # Reading does not modify the database
        logic.insertRow(caseId="c", added="n", value="3")
        rows = self._query(db, "SELECT caseId, removed, value, added, Timestamp FROM MyModule")
        self.assertEqual(rows[:2], [("a", "r1", "1", "", "2015/01/01 10:00:00"), ("b", "r2", "2", "", "2015/01/02 10:00:00")])
        self.assertEqual(rows[2][0:4], ("c", None, "3", "n"))
        # Copy of the original database, made only once
        self.assertEqual(self._query(logic.backupFilePath, "SELECT * FROM MyModule"),
                         [("a", "r1", "1", "2015/01/01 10:00:00", "first"), ("b", "r2", "2", "2015/01/02 10:00:00", "")])
        logic = CaseReportsLogic("MyModule", {"caseId": "Case Id", "added2": "New2"})
        logic.insertRow(caseId="d")
        self.assertEqual(len(self._query(logic.backupFilePath, "SELECT * FROM MyModule")), 2)
        self.assertEqual(self._query(db, "SELECT value FROM MyModule"), [("1",), ("2",), ("3",), (None,)])

        # Everything is exported
        fileName = os.path.join(self.folder, "export.csv")
        self.assertTrue(logic.exportCSV(fileName))
        with open(fileName, encoding="utf-8") as f:
            exported = list(csv.reader(f))
        self.assertEqual(exported[0], ["Case Id", "New2", "Timestamp", "AdditionalComments", "removed", "value", "added"])
        self.assertEqual(exported[1], ["a", "", "2015/01/01 10:00:00", "first", "r1", "1", ""])
        self.assertEqual(len(exported), 5)

    def test_reportsClean(self):
        """ Clean removes the rows from the file, and not only from the screen """
        logic = CaseReportsLogic("MyModule", {"caseId": "caseId"})
        other = CaseReportsLogic("Other", {"caseId": "caseId"})
        logic.insertRow(caseId="SECRETCASE")
        other.insertRow(caseId="kept")
        logic.clear()
        self.assertEqual(logic.tableNode.GetNumberOfRows(), 0)
        self.assertEqual(CaseReportsLogic("MyModule", {"caseId": "caseId"}).tableNode.GetNumberOfRows(), 0)
        self.assertEqual(CaseReportsLogic("Other", {"caseId": "caseId"}).tableNode.GetNumberOfRows(), 1)
        with open(logic.dbFilePath, "rb") as f:
            self.assertNotIn(b"SECRETCASE", f.read())
        # Only the existing copies are listed
        self.assertEqual(logic.getOtherDatabaseCopies(), [])
        old = os.path.join(self.folder, "old")
        os.makedirs(old)
        with open(os.path.join(old, "CIP.db"), "w") as f:
            f.write("old")
        with unittest.mock.patch.object(SlicerUtil, "getLegacySettingsDataFolders",
                                        return_value=[os.path.join(self.folder, "missing"), old]):
            self.assertEqual(logic.getOtherDatabaseCopies(), [os.path.join(old, "CIP.db")])

    def test_reportsCorruptedDatabase(self):
        """ A file that is not a database is reported and never replaced """
        os.makedirs(os.path.dirname(SlicerUtil.modulesDbPath()), exist_ok=True)
        with open(SlicerUtil.modulesDbPath(), "w") as f:
            f.write("this is not a database, but it could be important" * 10)
        logic = CaseReportsLogic("MyModule", {"caseId": "caseId"})
        self.assertIsNotNone(logic.storageError)
        with self.assertRaises(CaseReportsStorageError):
            logic.insertRow(caseId="a")
        with open(SlicerUtil.modulesDbPath()) as f:
            self.assertTrue(f.read().startswith("this is not a database"))

    def test_reportsWidget(self):
        """ Panel: save (with comments), open, clean """
        widget = CaseReportsWidget("MyModule", {"caseId": "caseId"})
        widget.setup()
        self.assertEqual(widget.storageWarningLabel.text, "")
        widget.additionalComentsTextEdit.setPlainText("it's\nfine")
        widget.addObservable(widget.EVENT_SAVE_BUTTON_CLICKED, lambda: widget.insertRow(caseId="a"))
        widget.saveButton.click()
        self.assertEqual(widget.logic.getLastRow()["AdditionalComments"], "it's  fine")
        slicer.mrmlScene.Clear(0)
        widget.onShowStoredData()
        self.assertEqual(widget.reportWindow.tableView.model().rowCount(), 1)
        widget.hideReportsWindow()
        with unittest.mock.patch.object(slicer.util, "confirmYesNoDisplay", return_value=False):
            widget.onRemoveStoredData()
        self.assertEqual(widget.logic.tableNode.GetNumberOfRows(), 1)
        with unittest.mock.patch.object(slicer.util, "confirmYesNoDisplay", return_value=True):
            widget.onRemoveStoredData()
        self.assertEqual(widget.logic.tableNode.GetNumberOfRows(), 0)
        widget.cleanup()
        self.assertIsNone(widget.logic.tableNode.GetScene())

    ########## CIP.logic
    def test_getNode(self):
        """ Search by id or by exact name """
        a = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "case[1]*")
        b = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "other")
        # A name equal to the id of another node: the id has priority
        c = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode")
        c.SetName(a.GetID())
        self.assertEqual(SlicerUtil.getNode(a.GetID()), a)
        self.assertEqual(SlicerUtil.getNode("case[1]*"), a)
        self.assertEqual(SlicerUtil.getNode("other"), b)
        for name in (None, "", "oth*", "missing"):
            self.assertIsNone(SlicerUtil.getNode(name))
        d = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode")
        d.SetName("other")
        self.assertEqual(SlicerUtil.getNode("other"), d)

    def _createVolume(self, array, name="volume", spacing=(1, 1, 1), nodeClass="vtkMRMLScalarVolumeNode"):
        """ Volume with a LPS orientation (as a regular CT) """
        node = slicer.util.addVolumeFromArray(array, name=name, nodeClassName=nodeClass)
        node.SetIJKToRASDirections(-1, 0, 0, 0, -1, 0, 0, 0, 1)
        node.SetSpacing(spacing)
        return node

    def test_cloneVolume(self):
        """ The copy is independent and it does not share the file of the original volume """
        ct = self._createVolume(np.arange(24, dtype=np.int16).reshape(2, 3, 4), spacing=(0.5, 0.6, 2))
        ct.AddDefaultStorageNode()
        ct.GetStorageNode().SetFileName(os.path.join(self.folder, "original.nrrd"))
        clone = SlicerUtil.cloneVolume(ct, "copy")
        self.assertIsNone(clone.GetStorageNode())
        self.assertNotEqual(clone.GetDisplayNodeID(), ct.GetDisplayNodeID())
        self.assertEqual(clone.GetSpacing(), (0.5, 0.6, 2))
        slicer.util.arrayFromVolume(clone)[:] = 0
        self.assertEqual(slicer.util.arrayFromVolume(ct).max(), 23)

    def test_changeContrastWindow(self):
        """ The volumes that do not have a display node (ex: a scene is being loaded) are skipped """
        nodes = SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode")
        created = []
        while len(nodes) < 2:
            node = slicer.vtkMRMLSliceCompositeNode()
            node.SetLayoutName("Test{}".format(len(nodes)))
            created.append(slicer.mrmlScene.AddNode(node))
            nodes = SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode")
        ct, other = self._createVolume(np.zeros((2, 3, 4)), "ct"), self._createVolume(np.zeros((2, 3, 4)), "other")
        displayNode = ct.GetDisplayNode()
        for i, volumeID in enumerate(("vtkMRMLScalarVolumeNodeNotLoadedYet", other.GetID())):
            for node in nodes:
                node.SetBackgroundVolumeID(None)
            nodes[0].SetBackgroundVolumeID(volumeID)
            # If there are views, they always create the display node of a volume that is displayed
            slicer.mrmlScene.RemoveNode(other.GetDisplayNode())
            if other.GetDisplayNode() is not None:
                break
            SlicerUtil.changeContrastWindow(350 + i, 40)
            nodes[1].SetBackgroundVolumeID(ct.GetID())
            SlicerUtil.changeContrastWindow(350 + i, 40)
            self.assertEqual((displayNode.GetWindow(), displayNode.GetLevel()), (350 + i, 40))
        for node in created:
            slicer.mrmlScene.RemoveNode(node)

    def test_findChild(self):
        parent = qt.QWidget()
        parent.setLayout(qt.QVBoxLayout())
        for name in ("a", "b", "b2"):
            button = qt.QPushButton(name)
            button.objectName = name
            parent.layout().addWidget(button)
        self.assertEqual(SlicerUtil.findChild(parent, "a").text, "a")
        self.assertIsNone(SlicerUtil.findChild(parent, "c"))
        self.assertIsNone(SlicerUtil.findChild(parent, "a", text="b"))
        self.assertEqual(len(SlicerUtil.findChildren(parent, "b*")), 2)
        with self.assertRaises(Exception):
            SlicerUtil.findChild(parent, "b*")

    def test_cli(self):
        """ A missing CLI is reported with a clear message """
        self.assertFalse(SlicerUtil.isCLIAvailable("NonExistingProgram"))
        with self.assertRaisesRegex(CLINotAvailableError, "NonExistingProgram"):
            SlicerUtil.runCLI("NonExistingProgram", {})
        n = slicer.mrmlScene.GetNumberOfNodes()
        if SlicerUtil.isCLIAvailable("ThresholdScalarVolume"):
            with self.assertRaises(CLIExecutionError):
                SlicerUtil.runCLI("ThresholdScalarVolume", {"ThresholdValue": 1})
            self.assertEqual(slicer.mrmlScene.GetNumberOfNodes(), n)

    def test_placeMode(self):
        """ The class of the markup is the expected one, and not the last one that was used in Slicer """
        selectionNode = slicer.app.applicationLogic().GetSelectionNode()
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        SlicerUtil.setRulersMode(True)
        self.assertEqual(selectionNode.GetActivePlaceNodeClassName(), "vtkMRMLMarkupsLineNode")
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.Place)
        SlicerUtil.setFiducialsCursorMode(True, True)
        self.assertEqual(selectionNode.GetActivePlaceNodeClassName(), "vtkMRMLMarkupsFiducialNode")
        self.assertEqual(interactionNode.GetPlaceModePersistence(), 1)
        SlicerUtil.setFiducialsCursorMode(False)
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.ViewTransform)
        with self.assertRaises(NotImplementedError):
            SlicerUtil.getRootAnnotationsNode()

    def test_util(self):
        labelmap = np.zeros((4, 5, 6), np.uint8)
        labelmap[1:4, 2, 3:5] = 7
        self.assertEqual(Util.centroid(labelmap, 7).tolist(), [2, 2, 4])    # 3.5 is rounded to the even number
        with self.assertRaises(ValueError):
            Util.centroid(labelmap, 1)
        slices = Util.get_labelmap_slices(labelmap)
        self.assertEqual(list(slices.keys()), [7])
        self.assertEqual(slices[7].tolist(), [1, 2, 3])
        ct = self._createVolume(np.zeros((2, 3, 4)), spacing=(0.5, 0.5, 2))
        ct.SetOrigin(10, 20, 30)
        self.assertEqual(Util.ijk_to_ras(ct, [2, 0, 1]), [9, 20, 32])
        self.assertEqual(Util.ras_to_ijk(ct, [9, 20, 32]), [2, 0, 1])
        matrix = np.array(Util.convert_vtk_matrix_to_list(Util.get_lps_to_ijk_transformation_matrix(ct)))
        self.assertEqual(matrix.dot([-9, -20, 32, 1]).tolist(), [2, 0, 1, 1])

    def test_geometryTopologyData(self):
        """ The points can be saved in a file and read again, whatever the text contains """
        g = GeometryTopologyData()
        g.coordinate_system = g.LPS
        g.lps_to_ijk_transformation_matrix = [[-1.9, 0, 0, 250], [0, -1.9, 0, 510], [0, 0, 2, 724], [0, 0, 0, 1]]
        g.spacing, g.origin, g.dimensions = (0.7, 0.7, 0.5), (180.0, 180.0, -700.5), (512, 512, 600)
        description = "a < b & c {0} \u00f1"
        g.add_point(Point(2, 5, 1, [2, 3.5, 3], description=description))
        g.add_bounding_box(BoundingBox(3, 2, 0, [2, 3.5, 3], [1, 1, 4]))
        fileName = os.path.join(self.folder, "points.xml")
        g.to_xml_file(fileName)
        r = GeometryTopologyData.from_xml_file(fileName)
        self.assertEqual(r.coordinate_system, g.LPS)
        self.assertEqual(r.lps_to_ijk_transformation_matrix_array.tolist(), g.lps_to_ijk_transformation_matrix)
        self.assertEqual(r.dimensions.tolist(), [512, 512, 600])
        self.assertEqual((r.points[0].description, r.points[0].coordinate), (description, [2, 3.5, 3]))
        self.assertEqual((r.bounding_boxes[0].start, r.bounding_boxes[0].size), ([2, 3.5, 3], [1, 1, 4]))
        self.assertEqual(r.seed_id, 3)
        self.assertEqual(r.to_xml(), g.to_xml())
        # Format of the file
        p = Point(2, 5, 1, [2, 3.5, 3], description="My desc", timestamp="2015-10-21 04:00:00", user_name="u", machine_name="m")
        self.assertEqual(p.to_xml().replace("\r\n", "").replace("  ", ""),
                         "<Point><Id>0</Id><ChestRegion>2</ChestRegion><ChestType>5</ChestType><ImageFeature>1</ImageFeature>"
                         "<Description>My desc</Description><Timestamp>2015-10-21 04:00:00</Timestamp><UserName>u</UserName>"
                         "<MachineName>m</MachineName><Coordinate><value>2</value><value>3.5</value><value>3</value></Coordinate></Point>")

    def test_geometryTopologyDataOldFiles(self):
        """ Files without ids and with several encodings """
        def point(id, name):
            return ("<Point>{}<ChestRegion>2</ChestRegion><ChestType>5</ChestType><UserName>{}</UserName>"
                    "<Coordinate><value>1</value><value>2</value><value>3.5</value></Coordinate></Point>").format(id, name)

        box = "<BoundingBox><Id></Id><ChestRegion>3</ChestRegion><ChestType>2</ChestType><Start><value>1</value></Start>" \
              "<Size><value>1</value></Size></BoundingBox>"
        text = "<GeometryTopologyData>" + point("", "Jos\u00e9") + point("<Id>7</Id>", "a") + point("", "b") + box + "</GeometryTopologyData>"
        for header, encoding in (("utf8", "utf-8"), ("UTF-8", "utf-8"), ("UTF-8", "utf-8-sig"), ("utf8", "utf-8-sig"), ("latin-1", "latin-1"),
                                 ("ISO-8859-1", "latin-1"), ("utf8", "latin-1"), ("unknown", "latin-1"), ("windows-1252", "cp1252"),
                                 ("UTF-16", "utf-16"), (None, "utf-8"), (None, "latin-1")):
            xml = ('<?xml version="1.0" encoding="{}"?>\n'.format(header) if header else "") + text
            fileName = os.path.join(self.folder, "points.xml")
            with open(fileName, "wb") as f:
                f.write(xml.encode(encoding))
            for g in (GeometryTopologyData.from_xml_file(fileName), GeometryTopologyData.from_xml(xml)):
                self.assertEqual([(p.id, p.user_name) for p in g.points], [(8, "Jos\u00e9"), (7, "a"), (9, "b")], (header, encoding))
                self.assertEqual((g.bounding_boxes[0].id, g.seed_id), (10, 11))
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            g.seed_id = 20
        p = Point(2, 5, 1, [1, 2, 3])
        g.add_point(p)
        self.assertEqual((p.id, g.seed_id), (20, 21))

    def test_pdfReporter(self):
        template = os.path.join(self.folder, "template.html")
        with open(template, "w", encoding="utf-8") as f:
            f.write("<html><body>\u00f1 @@NAME@@<img src='ACIL.png'></body></html>")
        reports = []
        output = os.path.join(self.folder, "report.pdf")
        self.assertTrue(PdfReporter().printPdf(template, {"@@NAME@@": "case"}, reports.append, pdfOutputPath=output,
                                               imagesFileList=[SlicerUtil.ACIL_LOGO_PATH]))
        self.assertEqual(reports, [output])
        with open(output, "rb") as f:
            self.assertEqual(f.read(4), b"%PDF")
        # The function is not called when there is no report
        self.assertFalse(PdfReporter().printPdf(template, {}, reports.append,
                                                pdfOutputPath=os.path.join(self.folder, "missing", "report.pdf")))
        self.assertEqual(len(reports), 1)

    def test_caseNames(self):
        """ Only the suffix at the end of the name is removed """
        self.assertEqual(SlicerUtil.filterVolumeName("case_1"), "case")
        self.assertEqual(SlicerUtil.filterVolumeName("case"), "case")
        self.assertEqual(SlicerUtil.filterVolumeName("case_1_1"), "case_1")
        self.assertEqual(SlicerUtil.filterVolumeName("a_10_b_1"), "a_10_b")
        self.assertEqual(Util.get_case_name_from_labelmap("case_lm"), "case")
        self.assertEqual(Util.get_case_name_from_labelmap("a_lm2_lm"), "a_lm2")
        self.assertEqual(SlicerUtil.getCaseNameFromLabelmap("case_partialLungLabelMap_1"), "case")

    ########## MIP viewer
    def _getSliceMaximum(self, sliceName):
        """ Maximum of the values that are displayed in a 2D window """
        slicer.app.processEvents()
        reslice = slicer.app.layoutManager().sliceWidget(sliceName).sliceLogic().GetBackgroundLayer().GetReslice()
        reslice.Update()
        return reslice.GetOutput().GetScalarRange()[1]

    def test_mipViewer(self):
        """ The projection includes the voxels that are inside of the slab (in mm) whatever the spacing is, and the views of the
        user are restored """
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            return self._skip("The MIP viewer needs the main window")
        SlicerUtil.changeLayoutToFourUp()
        red = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeRed")
        yellow = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeYellow")
        widget = MIPViewerWidget(None)
        widget.setup()
        self.assertFalse(widget.isActive)
        self.assertEqual(widget.currentLayout, widget.LAYOUT_DEFAULT)
        widget.executeCurrentSettings()     # There are no volumes
        self.assertFalse(widget.isActive)

        for spacing in (2.0, 1.0, 0.5):
            slices = int(80 / spacing)
            array = np.zeros((slices, 32, 32), np.int16)
            array[slices // 2 + int(8 / spacing), 16, 16] = 100      # 8 mm above the central slice
            array[slices // 2 - int(14 / spacing), 16, 16] = 1000    # 14 mm below
            array[slices // 2 - int(4 / spacing), 8, 8] = -500       # 4 mm below
            ct = self._createVolume(array, spacing=(2, 2, spacing))
            ct.GetDisplayNode().SetInterpolate(False)
            SlicerUtil.setActiveVolumeIds(ct.GetID())
            SlicerUtil.centerAllVolumes()
            center = Util.ijk_to_ras(ct, [16, 16, slices // 2])
            red.SetSliceOffset(center[2])
            self.assertEqual(self._getSliceMaximum("Red"), 0)
            before = [slicer.util.arrayFromVTKMatrix(n.GetSliceToRAS()) for n in (red, yellow)]

            # MIP of 20 mm. It includes 10 mm in each direction
            widget.setCurrentSpacingInMm(widget.OPERATION_MIP, 20)
            widget.singleSlideViewButton.click()
            self.assertEqual(widget.currentLayout, widget.LAYOUT_RED_ONLY)
            self.assertTrue(widget.isActive)
            self.assertEqual(self._getSliceMaximum("Red"), 100, "Spacing {}".format(spacing))
            widget.setCurrentSpacingInMm(widget.OPERATION_MIP, 10)
            self.assertEqual(self._getSliceMaximum("Red"), 0)
            widget.setCurrentSpacingInMm(widget.OPERATION_MIP, 40)
            self.assertEqual(self._getSliceMaximum("Red"), 1000)

            # Side by side: the first window displays a regular slice
            widget.sideBySideViewButton.click()
            self.assertEqual(self._getSliceMaximum("Red"), 0)
            yellow.SetSliceOffset(center[2])
            self.assertEqual(self._getSliceMaximum("Yellow"), 1000)

            # MIP and MinIP
            widget.setCurrentSpacingInMm(widget.OPERATION_MinIP, 10)
            widget.maxMinCompareViewButton.click()
            self.assertEqual(widget.currentOperation, widget.OPERATION_MIP_MinIP)
            green = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeGreen")
            green.SetSliceOffset(center[2])
            slicer.app.processEvents()
            reslice = layoutManager.sliceWidget("Green").sliceLogic().GetBackgroundLayer().GetReslice()
            reslice.Update()
            self.assertEqual(reslice.GetOutput().GetScalarRange(), (-500, 0))

            # 3x3 and back to a single window
            widget.threeOverThreeViewButton.click()
            self.assertTrue(slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeGreen+").GetSlabReconstructionEnabled())
            widget.singleSlideViewButton.click()
            self.assertEqual(widget.currentPlane, widget.PLANE_AXIAL)

            # Everything is restored
            widget.resetViewButton.click()
            self.assertFalse(widget.isActive)
            self.assertEqual(widget.currentLayout, widget.LAYOUT_DEFAULT)
            self.assertEqual(layoutManager.layout, slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)
            for node, matrix in zip((red, yellow), before):
                self.assertFalse(node.GetSlabReconstructionEnabled())
                np.testing.assert_allclose(slicer.util.arrayFromVTKMatrix(node.GetSliceToRAS()), matrix, atol=1e-9)
            self.assertEqual(self._getSliceMaximum("Red"), 0)

        # The slab that the user was using is restored when leaving the module, and the projection when coming back
        red.SetSlabReconstructionThickness(7)
        red.SetSlabReconstructionOversamplingFactor(3)
        red.SetSlabReconstructionType(vtk.VTK_IMAGE_SLAB_MEAN)
        red.SetSlabReconstructionEnabled(True)
        crosshairNode = slicer.mrmlScene.GetFirstNodeByClass("vtkMRMLCrosshairNode")
        widget.singleSlideViewButton.click()
        self.assertEqual(red.GetSlabReconstructionType(), vtk.VTK_IMAGE_SLAB_MAX)
        widget.exit()
        self.assertEqual((red.GetSlabReconstructionThickness(), red.GetSlabReconstructionOversamplingFactor(),
                          red.GetSlabReconstructionType(), bool(red.GetSlabReconstructionEnabled())),
                         (7, 3, vtk.VTK_IMAGE_SLAB_MEAN, True))
        self.assertEqual(crosshairNode.GetCrosshairMode(), 0)
        widget.enter()
        self.assertEqual(red.GetSlabReconstructionType(), vtk.VTK_IMAGE_SLAB_MAX)
        self.assertEqual(crosshairNode.GetCrosshairMode(), 1)
        # Another volume with a different spacing: the thickness is the same
        ct2 = self._createVolume(np.zeros((40, 32, 32), np.int16), spacing=(2, 2, 2.5))
        SlicerUtil.setActiveVolumeIds(ct2.GetID())
        self.assertEqual(red.GetSlabReconstructionOversamplingFactor(), 2.5)
        widget.cleanup()
        self.assertEqual(red.GetSlabReconstructionThickness(), 7)
        red.SetSlabReconstructionEnabled(False)
        # Crosshair property
        widget.isCrosshairEnabled = False
        self.assertFalse(widget.isCrosshairEnabled)

    def test_mipViewerContext(self):
        """ Enhanced visualization of the vessels (used by CIP_LesionModel) """
        if slicer.app.layoutManager() is None:
            return self._skip("The MIP viewer needs the main window")
        SlicerUtil.changeLayoutToFourUp()
        ct = self._createVolume(np.zeros((40, 32, 32), np.int16), spacing=(1, 1, 1))
        SlicerUtil.setActiveVolumeIds(ct.GetID())
        widget = MIPViewerWidget(None, MIPViewerWidget.CONTEXT_VASCULATURE)
        widget.setup()
        widget.activateEnhacedVisualization(True)
        self.assertEqual(slicer.app.layoutManager().layout, widget.LAYOUT_SIDE_BY_SIDE)
        yellow = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeYellow")
        self.assertEqual((yellow.GetOrientation(), yellow.GetSlabReconstructionThickness()), ("Axial", 20))
        widget.activateEnhacedVisualization(False)
        self.assertEqual(slicer.app.layoutManager().layout, slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)
        self.assertEqual(yellow.GetOrientation(), "Sagittal")
        self.assertFalse(yellow.GetSlabReconstructionEnabled())
        widget.cleanup()

    ########## Rulers
    def test_rulers(self):
        """ The rulers are found by module, volume and role, and they do not have a length until the two points are placed """
        volumes = [self._createVolume(np.zeros((4, 5, 6)), name) for name in ("ct", "ct2")]
        rulers = VolumeRulers("CIP_Test", "test rulers")
        other = VolumeRulers("CIP_Other")
        a, isNew = rulers.getOrCreate(volumes[0], "PA", color=(0.5, 0.5, 1))
        self.assertTrue(isNew)
        self.assertEqual(rulers.getOrCreate(volumes[0].GetID(), "PA"), (a, False))
        b = rulers.getOrCreate(volumes[1], "PA")[0]
        c = other.getOrCreate(volumes[0], "PA")[0]
        self.assertEqual(len(set((a, b, c))), 3)
        self.assertEqual([n.GetName() for n in (a, b, c)], ["PA"] * 3)
        self.assertEqual((rulers.find(volumes[1], "PA"), rulers.find(volumes[1], "A"), rulers.find(None, "PA")), (b, None, None))
        self.assertEqual((rulers.getVolume(b), rulers.getRole(b)), (volumes[1], "PA"))
        self.assertEqual((rulers.findAll(), rulers.findAll(volumes[0]), other.findAll()), ([a, b], [a], [c]))
        # There is not any volume selected
        self.assertEqual((rulers.findAll(""), rulers.getRoles(""), rulers.find("", "PA")), ([], [], None))
        self.assertEqual(a.GetDisplayNode().GetSelectedColor(), (0.5, 0.5, 1))
        with self.assertRaises(ValueError):
            rulers.getOrCreate("missing", "PA")
        self.assertEqual(len(slicer.util.getNodesByClass("vtkMRMLMarkupsLineNode")), 3)

        # Length. A line with one point is not a measurement
        calls = []
        def callback(node, event):
            calls.append(node)
        rulers.addObserver(a, callback)
        rulers.addObserver(a, callback)
        self.assertIsNone(rulers.getLength(a))
        self.assertIsNone(rulers.getLength(None))
        a.AddControlPointWorld(vtk.vtkVector3d(10, 20, 30))
        self.assertIsNone(rulers.getLength(a))
        self.assertIsNone(rulers.getEndpoints(a))
        self.assertGreater(len(calls), 0)
        rulers.setEndpoints(a, [10, 20, 30, 0], [13, 24, 30, 0])
        self.assertAlmostEqual(rulers.getLength(a), 5)
        self.assertEqual(rulers.getEndpoints(a), ([10, 20, 30], [13, 24, 30]))
        del calls[:]
        rulers.setEndpoints(a, [10, 20, 30], [16, 28, 30])
        self.assertAlmostEqual(rulers.getLength(a), 10)
        self.assertGreater(len(calls), 0)
        rulers.removeObservers()
        del calls[:]
        rulers.setEndpoints(a, [0, 0, 0], [1, 0, 0])
        self.assertEqual(calls, [])

        # Visibility
        rulers.setVisible(volumes[0], False)
        self.assertEqual([n.GetDisplayVisibility() for n in (a, b, c)], [0, 1, 1])
        rulers.hideAll()
        self.assertEqual([n.GetDisplayVisibility() for n in (a, b, c)], [0, 0, 1])

        # Folders
        shNode = slicer.mrmlScene.GetSubjectHierarchyNode()
        d = rulers.getOrCreate(volumes[0], "A")[0]
        folders = [shNode.GetItemParent(shNode.GetItemByDataNode(n)) for n in (a, d, b, c)]
        self.assertEqual(folders[0], folders[1])
        self.assertEqual(len(set(folders)), 3)
        self.assertEqual(shNode.GetItemName(folders[0]), "ct test rulers")
        rulers.removeIncomplete(volumes[0])
        self.assertEqual(rulers.findAll(volumes[0]), [a])
        rulers.removeAll(volumes[0])
        self.assertEqual(rulers.findAll(), [b])
        self.assertEqual(shNode.GetItemByName("ct test rulers"), shNode.GetInvalidItemID())

    def test_rulersSavedScene(self):
        """ The rulers are found after saving and loading the scene, also when the ids change """
        ct = self._createVolume(np.zeros((4, 5, 6)), "ct")
        rulers = VolumeRulers("CIP_Test")
        rulers.setEndpoints(rulers.getOrCreate(ct, "PA")[0], [0, 0, 0], [3, 4, 0])
        fileName = os.path.join(self.folder, "scene.mrb")
        self.assertTrue(slicer.util.saveScene(fileName))
        slicer.mrmlScene.Clear(0)
        previous = self._createVolume(np.zeros((4, 5, 6)), "previous")
        slicer.util.loadNodeFromFile(fileName, "SceneFile", {"clear": False})
        ct = slicer.util.getNode("ct")
        self.assertNotEqual(ct.GetID(), previous.GetID())
        self.assertEqual(rulers.findAll(previous), [])
        self.assertAlmostEqual(rulers.getLength(rulers.find(ct, "PA")), 5)

    def _createAnnotationRuler(self, parentName, name, start, end):
        """ Ruler in the hierarchy that was created by the old versions of the modules """
        parent = slicer.mrmlScene.GetFirstNodeByName(parentName)
        if parent is None:
            parent = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLAnnotationHierarchyNode", parentName)
        ruler = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLAnnotationRulerNode")
        ruler.SetName(name)
        ruler.SetPosition1(start)
        ruler.SetPosition2(end)
        wrapper = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLAnnotationHierarchyNode")
        wrapper.SetParentNodeID(parent.GetID())
        wrapper.SetAssociatedNodeID(ruler.GetID())

    def test_rulersOldScene(self):
        """ The rulers of the old Annotations module are assigned to the right volume """
        ct1 = self._createVolume(np.zeros((4, 5, 6)), "ct1")
        ct2 = self._createVolume(np.zeros((4, 5, 6)), "ct2")
        for i, ct in enumerate((ct1, ct2)):
            self._createAnnotationRuler(ct.GetID() + "_paaRulersNode", "PA", [0, 0, 0], [10 + i, 0, 0])
            self._createAnnotationRuler(ct.GetID() + "_paaRulersNode", "A", [0, 0, 0], [20 + i, 0, 0])
            self._createAnnotationRuler(ct.GetID() + "_rvlvRulersNode", "RV", [0, 0, 0], [30 + i, 0, 0])
            self._createAnnotationRuler(ct.GetID() + "_avRulersNode", "AL_3", [0, 0, 0], [40 + i, 0, 0])
            self._createAnnotationRuler(ct.GetName() + "_Rulers_2", "W", [0, 0, 0], [50 + i, 0, 0])
        self._createAnnotationRuler("vtkMRMLScalarVolumeNode77_paaRulersNode", "PA", [0, 0, 0], [99, 0, 0])
        fileName = os.path.join(self.folder, "scene.mrml")
        slicer.mrmlScene.SetRootDirectory(self.folder)
        for ct in (ct1, ct2):
            slicer.util.saveNode(ct, os.path.join(self.folder, ct.GetName() + ".nrrd"))
        self.assertTrue(slicer.mrmlScene.Commit(fileName))
        slicer.mrmlScene.Clear(0)

        for clear in (True, False):
            # The second time, the scene is added to another one that already has volumes with those ids
            existing = [] if clear else slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
            slicer.util.loadNodeFromFile(fileName, "SceneFile", {"clear": clear})
            for i, name in enumerate(("ct1", "ct2")):
                cts = [n for n in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode") if n.GetName().startswith(name) and n not in existing]
                self.assertEqual(len(cts), 1)
                for owner, role, length in (("CIP_PAARatio", "PA", 10), ("CIP_PAARatio", "A", 20), ("CIP_RVLVRatio", "RV", 30),
                                            ("CIP_AVRatio", "AL_3", 40), ("CIP_LesionModel", "W_2", 50)):
                    rulers = VolumeRulers(owner)
                    self.assertAlmostEqual(rulers.getLength(rulers.find(cts[0], role)), length + i)
            # The volume of this ruler is not in the scene
            self.assertEqual(len(VolumeRulers("CIP_PAARatio").findAll()), 4 if clear else 8)

    def test_rulersPlacement(self):
        """ Place a ruler with the mouse """
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            return self._skip("The placement of rulers needs the main window")
        SlicerUtil.changeLayoutToFourUp()
        ct = self._createVolume(np.zeros((20, 64, 64), np.int16))
        SlicerUtil.setActiveVolumeIds(ct.GetID())
        SlicerUtil.centerAllVolumes()
        SlicerUtil.setFiducialsCursorMode(True)     # Another class was used before
        rulers = VolumeRulers("CIP_Test")
        node = rulers.startPlacement(ct, "PA")
        self.assertTrue(rulers.isPlacing(node))
        slicer.app.processEvents()
        interactor = layoutManager.sliceWidget("Red").sliceView().interactor()
        width, height = interactor.GetSize()
        xyToRas = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeRed").GetXYToRAS()
        clicked = []
        for i, x in enumerate((width // 3, width // 2)):
            interactor.SetEventInformation(x, height // 2)
            interactor.EnterEvent()
            interactor.MouseMoveEvent()
            slicer.app.processEvents()
            # The size of the view can still be changing after the layout was modified, so get the position now
            clicked.append(xyToRas.MultiplyPoint((x, height // 2, 0, 1))[:3])
            interactor.LeftButtonPressEvent()
            interactor.LeftButtonReleaseEvent()
            slicer.app.processEvents()
            self.assertEqual(rulers.isComplete(node), i == 1)
        self.assertEqual(slicer.util.getNodesByClass("vtkMRMLMarkupsLineNode"), [node])
        self.assertEqual(slicer.util.getNodesByClass("vtkMRMLMarkupsFiducialNode"), [])
        self.assertFalse(rulers.isPlacing(node))
        np.testing.assert_allclose(rulers.getEndpoints(node), clicked, atol=1e-3)
        self.assertAlmostEqual(rulers.getLength(node), np.linalg.norm(np.subtract(*clicked)), places=3)
        self.assertGreater(rulers.getLength(node), 1)
        # Place it again and cancel
        self.assertEqual(rulers.startPlacement(ct, "PA"), node)
        self.assertIsNone(rulers.getLength(node))
        rulers.remove(node)
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.ViewTransform)

    ########## Segment editor
    def test_labelmapSegmentEditor(self):
        """ The value of the labels does not change, whatever they are, and each one has its own range of editable intensities """
        array = np.zeros((6, 8, 10), np.int16)
        array[:, :, 5:] = 100
        ct = self._createVolume(array, "ct", spacing=(0.5, 0.6, 2))
        colorNode = SlicerUtil.createNewColormapNode("colors", 20509)
        colorNode.SetColor(13591, "Fat", 1, 0, 0, 1)
        colorNode.SetColor(20508, "Muscle", 0, 1, 0, 1)
        labels = np.zeros(array.shape, np.uint16)
        labels[1, 2, 3], labels[2:4, 1:3, 6:8], labels[5, 7, 9] = 20508, 13591, 7
        labelmap = self._createVolume(labels, "lm", (0.5, 0.6, 2), "vtkMRMLLabelMapVolumeNode")

        editor = LabelmapSegmentEditor(None, "CIP_Test", ["Paint", "Threshold"])
        with self.assertRaises(ValueError):
            editor.loadLabelmap(labelmap)
        editor.setColorNode(colorNode)
        editor.setIntensityRange(13591, (50, 150))
        editor.setSourceVolume(ct)
        segmentationNode = editor.loadLabelmap(labelmap)
        self.assertEqual(editor.segmentationNode, segmentationNode)
        self.assertEqual(editor.getLabels(), [7, 13591, 20508])
        segment = segmentationNode.GetSegmentation().GetSegment(editor.getSegmentID(13591))
        self.assertEqual((segment.GetName(), segment.GetColor()), ("Fat", (1, 0, 0)))
        exported = editor.exportLabelmap()
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(exported), labels)
        self.assertEqual(exported.GetDisplayNode().GetColorNode(), colorNode)
        self.assertEqual(slicer.modules.volumes.logic().CheckForLabelVolumeValidity(ct, exported), "")

        # Ranges
        selected = []
        editor.addObservable(editor.EVENT_LABEL_SELECTED, selected.append)
        node = editor.segmentEditorNode
        editor.selectLabel(7)
        self.assertFalse(node.GetSourceVolumeIntensityMask())
        editor.selectLabel(13591)
        self.assertEqual(editor.currentLabel, 13591)
        self.assertTrue(node.GetSourceVolumeIntensityMask())
        self.assertEqual(node.GetSourceVolumeIntensityMaskRange(), (50, 150))
        self.assertEqual(selected, [7, 13591])

        # The range limits the voxels that are modified, and the labels are exclusive
        editor.setActiveEffect("Threshold")
        self.assertEqual(editor.widget.activeEffect() is None, slicer.app.layoutManager() is None)
        effect = editor.widget.effectByName("Threshold")
        mask = slicer.vtkOrientedImageData()
        mask.DeepCopy(effect.selectedSegmentLabelmap())
        full = np.zeros(array.shape, np.uint8)
        full[5] = 1
        ijkToRAS = vtk.vtkMatrix4x4()
        ct.GetIJKToRASMatrix(ijkToRAS)
        mask.SetDimensions(10, 8, 6)
        mask.SetImageToWorldMatrix(ijkToRAS)
        mask.AllocateScalars(vtk.VTK_UNSIGNED_CHAR, 1)
        mask.GetPointData().SetScalars(vtk.util.numpy_support.numpy_to_vtk(full.ravel(), deep=True))
        effect.modifySelectedSegmentByLabelmap(mask, effect.ModificationModeAdd)
        editor.setActiveEffect(None)
        expected = labels.copy()
        expected[5, :, 5:] = 13591
        editor.exportLabelmap(exported)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(exported), expected)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(labelmap), labels)

        # The user modifies the range of the current label
        node.SetSourceVolumeIntensityMaskRange(60, 90)
        editor.selectLabel(20508)
        self.assertIsNone(editor.getIntensityRange(20508))
        self.assertFalse(node.GetSourceVolumeIntensityMask())
        self.assertEqual(editor.getIntensityRange(13591), (60, 90))
        editor.selectLabel(13591)
        self.assertEqual(node.GetSourceVolumeIntensityMaskRange(), (60, 90))

        # Labels without a segment
        editor.selectLabel(3)
        self.assertEqual(segmentationNode.GetSegmentation().GetSegment(editor.getSegmentID(3)).GetName(), "Label 3")
        editor.exportLabelmap(exported)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(exported), expected)

        # Volumes that are not labelmaps. The current segments are kept, also when the same node would be used again
        numberOfNodes = slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode")
        for value in (-1, 0.5, np.nan):
            wrong = labels.astype(np.float32)
            wrong[0, 0, 0] = value
            wrongNode = self._createVolume(wrong, "wrong", (0.5, 0.6, 2), "vtkMRMLLabelMapVolumeNode")
            for node in (None, segmentationNode):
                with self.assertRaisesRegex(ValueError, "is not a labelmap"):
                    editor.loadLabelmap(wrongNode, node)
            self.assertEqual(editor.segmentationNode, segmentationNode)
            self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), numberOfNodes)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(editor.exportLabelmap(exported)), expected)

        # Another volume
        with self.assertRaises(ValueError):
            editor.setSourceVolume(self._createVolume(np.zeros((3, 3, 3)), "other"))
            editor.loadLabelmap(labelmap)
        self.assertIsNone(editor.segmentationNode)

        # The editor can be used after closing the scene
        slicer.mrmlScene.Clear(0)
        ct = self._createVolume(array, "ct")
        editor.enter()
        editor.setSourceVolume(ct)
        editor.loadLabelmap()
        editor.selectLabel(13591)
        self.assertEqual(np.count_nonzero(slicer.util.arrayFromVolume(editor.exportLabelmap())), 0)
        editor.exit()
        editor.cleanup()

    def _createTransform(self, isLinear=True):
        """ Transform that moves the volumes of the tests completely out of their original position """
        if isLinear:
            node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
            node.SetMatrixTransformToParent(slicer.util.vtkMatrixFromArray(
                np.array([[0, -1, 0, 500], [1, 0, 0, 20], [0, 0, 1, 7], [0, 0, 0, 1]], float)))
            return node
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLGridTransformNode")
        grid = vtk.vtkImageData()
        grid.SetDimensions(2, 2, 2)
        grid.SetOrigin(-1000, -1000, -1000)
        grid.SetSpacing(2000, 2000, 2000)
        grid.AllocateScalars(vtk.VTK_DOUBLE, 3)
        for i, displacement in enumerate((60, -40, 33)):
            grid.GetPointData().GetScalars().FillComponent(i, displacement)
        transform = slicer.vtkOrientedGridTransform()
        transform.SetDisplacementGridData(grid)
        node.SetAndObserveTransformToParent(transform)
        return node

    def test_labelmapSegmentEditorTransforms(self):
        """ The labels stay in the same voxels of the volume when its position changes, before or after the labelmap is loaded """
        labels = np.zeros((6, 8, 10), np.int16)
        labels[1:3, 2:4, 3:6], labels[4, 5:7, 8], labels[5, 7, 9] = 20508, 13591, 7
        editor = LabelmapSegmentEditor(None, "CIP_Test")

        def load(transform=None, labelmapTransform=None):
            slicer.mrmlScene.Clear(0)
            nodes = [self._createVolume(np.zeros(labels.shape), "ct", (0.5, 0.75, 2)),
                     self._createVolume(labels, "lm", (0.5, 0.75, 2), "vtkMRMLLabelMapVolumeNode")]
            for node in nodes:
                node.SetOrigin(10, -20, 30)
                node.SetIJKToRASDirections(-0.8, 0.6, 0, -0.6, -0.8, 0, 0, 0, 1)
            transformNode = None if transform is None else self._createTransform(transform == "linear")
            if transformNode is not None:
                nodes[0].SetAndObserveTransformNodeID(transformNode.GetID())
            if labelmapTransform:
                nodes[1].SetAndObserveTransformNodeID((transformNode or self._createTransform()).GetID())
            editor.setSourceVolume(nodes[0])
            return nodes[0], editor.loadLabelmap(nodes[1]), transformNode

        def check(ct, expected=labels):
            exported = editor.exportLabelmap()
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(exported), expected)
            self.assertTrue(editor.hasVolumeGeometry(exported))
            for node in (exported, editor.segmentationNode):
                self.assertEqual(node.GetTransformNodeID(), ct.GetTransformNodeID())
            slicer.mrmlScene.RemoveNode(exported)

        for transform in ("linear", "nonlinear"):
            for labelmapTransform in (False, True):
                ct, segmentationNode, transformNode = load(transform, labelmapTransform)
                check(ct)
            ct.SetAndObserveTransformNodeID(None)
            check(ct)
            # Apply the transform while the labels are being edited
            ct.SetAndObserveTransformNodeID(transformNode.GetID())
            self.assertEqual(segmentationNode.GetTransformNodeID(), transformNode.GetID())
            check(ct)

        # Harden the transform. The voxels of the volume are modified only if it is not linear. In this case, compare the result with
        # the labelmap that Slicer creates
        deformed = self._createVolume(labels, "deformed", (0.5, 0.75, 2), "vtkMRMLLabelMapVolumeNode")
        deformed.CopyOrientation(ct)
        deformed.SetAndObserveTransformNodeID(transformNode.GetID())
        deformed.HardenTransform()
        ct.HardenTransform()
        self.assertEqual(ct.GetOrigin(), deformed.GetOrigin())
        check(ct, slicer.util.arrayFromVolume(deformed))
        for order in ((0, ), (1, ), (0, 1), (1, 0)):
            nodes = load("linear")
            for i in order:
                nodes[i].HardenTransform()
            check(nodes[0])
        # The same, but the user is editing another volume
        for order in ((0, ), (1, ), (0, 1), (1, 0)):
            nodes = load("linear")
            editor.setSourceVolume(self._createVolume(np.zeros((3, 3, 3)), "other"))
            editor.loadLabelmap()
            for i in order:
                nodes[i].HardenTransform()
            editor.setSourceVolume(nodes[0])
            editor.editSegmentation(nodes[1])
            check(nodes[0])

        # Other changes in the position
        ct, segmentationNode, _ = load()
        segmentationNode.SetAndObserveTransformNodeID(self._createTransform().GetID())
        slicer.app.processEvents()
        self.assertIsNone(segmentationNode.GetTransformNodeID())
        check(ct)
        exported = editor.exportLabelmap()
        ct.SetSpacing(1, 1, 3)
        self.assertFalse(editor.hasVolumeGeometry(exported))
        check(ct)
        ct.SetOrigin(500, 0, 0)
        check(ct)

        # The position is saved with the scene
        ct = load("linear")[0]
        ct.CreateDefaultStorageNode()
        fileName = os.path.join(self.folder, "scene.mrb")
        self.assertTrue(slicer.util.saveScene(fileName))
        slicer.mrmlScene.Clear(0)
        slicer.util.loadScene(fileName)
        ct = slicer.util.getFirstNodeByClassByName("vtkMRMLScalarVolumeNode", "ct")
        editor.setSourceVolume(ct)
        editor.editSegmentation(slicer.util.getNodesByClass("vtkMRMLSegmentationNode")[0])
        check(ct)
        ct.HardenTransform()
        check(ct)

        # The changes that cannot be followed are errors. The labels are never lost silently
        with self.assertRaisesRegex(ValueError, "different transforms"):
            load(None, True)
        ct, segmentationNode, _ = load("nonlinear")
        segmentationNode.HardenTransform()
        with self.assertRaisesRegex(ValueError, "was hardened"):
            editor.exportLabelmap()
        ct = load()[0]
        slicer.util.updateVolumeFromArray(ct, np.zeros((7, 8, 10)))
        with self.assertRaisesRegex(ValueError, "number of voxels"):
            editor.exportLabelmap()
        segmentationNode = load()[1]
        transform = vtk.vtkTransform()
        transform.Translate(1000, 0, 0)
        segmentationNode.GetSegmentation().ApplyLinearTransform(transform)
        with self.assertRaisesRegex(ValueError, "is out of the volume"):
            editor.exportLabelmap()
        editor.cleanup()

    ########## Preprocessing
    def test_preProcessingFilter(self):
        """ The CT is filtered only once, only when the user asks for it, and the original volume is never modified """
        for cli in ("MedianImageFilter", "GaussianBlurImageFilter"):
            if not SlicerUtil.isCLIAvailable(cli):
                return self._skip("{} is not available".format(cli))
        array = np.random.default_rng(1).integers(-1000, 200, (5, 9, 9)).astype(np.int16)
        ct = self._createVolume(array.copy(), "ct", (0.5, 0.6, 2))
        parent = qt.QWidget()
        parent.setLayout(qt.QVBoxLayout())
        widget = PreProcessingWidget("CIP_Test", parent)
        widget.setup()
        widget.MedianFilterRadioButton.setChecked(True)
        # Off
        self.assertEqual((widget.getVolumeForLabelMap(ct), widget.getVolumeForAnalysis(ct)), (ct, ct))
        # Only for the labelmap
        widget.filterOnRadioButton.setChecked(True)
        filtered = widget.getVolumeForLabelMap(ct)
        self.assertNotEqual(filtered, ct)
        self.assertEqual(widget.getVolumeForAnalysis(ct), ct)
        result = slicer.util.arrayFromVolume(filtered).copy()
        for k, j, i in ((1, 1, 1), (2, 4, 5), (3, 7, 7)):
            self.assertEqual(result[k, j, i], np.median(array[k-1:k+2, j-1:j+2, i-1:i+2]))
        self.assertEqual(filtered.GetSpacing(), ct.GetSpacing())
        # For the analysis too. It is not filtered again
        widget.filterApplication.setChecked(True)
        for volume in (ct, filtered):
            time = filtered.GetImageData().GetMTime()
            self.assertEqual(widget.getVolumeForAnalysis(volume), filtered)
            self.assertEqual(filtered.GetImageData().GetMTime(), time)
        # Other parameters: from the original volume and in the same node
        widget.HeavyOption.setChecked(True)
        self.assertEqual(widget.filterInputCT(filtered), filtered)
        self.assertEqual(slicer.util.arrayFromVolume(filtered)[3, 4, 4], np.median(array[2:5, 1:8, 1:8]))
        widget.SmoothOption.setChecked(True)
        widget.filterInputCT(ct)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(filtered), result)
        # The CT changed
        slicer.util.arrayFromVolume(ct)[:] = 7
        slicer.util.arrayFromVolumeModified(ct)
        array[:] = 7
        self.assertEqual(slicer.util.arrayFromVolume(widget.filterInputCT(ct)).max(), 7)
        # Each CT has its own volume
        ct2 = self._createVolume(array + 1, "ct2")
        widget.GaussianFilterRadioButton.setChecked(True)
        filtered2 = widget.filterInputCT(ct2)
        self.assertNotEqual(filtered2, filtered)
        self.assertEqual(slicer.util.arrayFromVolume(filtered2)[2, 4, 4], 8)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct), array)
        # A program that is not available
        widget.NLMFilterRadioButton.setChecked(True)
        if not SlicerUtil.isCLIAvailable("GenerateNLMFilteredImage"):
            with self.assertRaises(CLINotAvailableError):
                widget.filterInputCT(ct2)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct2), array + 1)

    def test_preProcessingFilterGeometry(self):
        """ The filtered volume has the current geometry of the CT, also when it changes after filtering """
        if not SlicerUtil.isCLIAvailable("GaussianBlurImageFilter"):
            return self._skip("GaussianBlurImageFilter is not available")

        def getMatrix(node):
            matrix = vtk.vtkMatrix4x4()
            node.GetIJKToRASMatrix(matrix)
            return slicer.util.arrayFromVTKMatrix(matrix)

        array = np.random.default_rng(1).integers(-1000, 200, (7, 9, 9)).astype(np.int16)
        ct = self._createVolume(array.copy(), "ct", (0.5, 0.6, 2))
        logic = PreProcessingLogic("CIP_Test")
        filtered = logic.getFilteredCT(ct, "Gaussian", sigma=1.0)
        firstResult = slicer.util.arrayFromVolume(filtered).copy()

        def check():
            self.assertEqual(logic.getFilteredCT(ct, "Gaussian", sigma=1.0), filtered)
            np.testing.assert_array_equal(getMatrix(filtered), getMatrix(ct))
            self.assertEqual(filtered.GetTransformNodeID(), ct.GetTransformNodeID())
            # The same voxels that are obtained when the current CT is filtered for the first time
            other = PreProcessingLogic("CIP_Test").getFilteredCT(ct, "Gaussian", sigma=1.0)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(filtered), slicer.util.arrayFromVolume(other))
            slicer.mrmlScene.RemoveNode(other)

        # The size of the filter is in mm, so the voxels depend on the spacing
        ct.SetSpacing(1, 1, 3)
        ct.SetOrigin(10, 20, 30)
        check()
        self.assertFalse(np.array_equal(slicer.util.arrayFromVolume(filtered), firstResult))
        # Transform: it does not modify the voxels, so the CT is not filtered again
        transform = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        matrix = vtk.vtkMatrix4x4()
        matrix.SetElement(0, 3, 50)
        transform.SetMatrixTransformToParent(matrix)
        ct.SetAndObserveTransformNodeID(transform.GetID())
        time = filtered.GetImageData().GetMTime()
        check()
        self.assertEqual(filtered.GetTransformNodeID(), transform.GetID())
        self.assertEqual(filtered.GetImageData().GetMTime(), time)
        ct.HardenTransform()
        self.assertEqual(ct.GetOrigin(), (60, 20, 30))
        check()
        self.assertIsNone(filtered.GetTransformNodeID())
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct), array)

    def test_preProcessingFastLabelmap(self):
        """ The labelmap created in fast mode has the geometry of the CT, also when the number of rows or columns is odd """
        if not SlicerUtil.isCLIAvailable("ResampleScalarVolume"):
            return self._skip("ResampleScalarVolume is not available")

        class Logic(PreProcessingLogic):
            def runPartialLungLabelMapCLI(self, input_ct, label_map):
                # Simulate the program with a threshold
                array = (slicer.util.arrayFromVolume(input_ct) < -500).astype(np.int16)
                slicer.util.updateVolumeFromArray(label_map, array)
                matrix = vtk.vtkMatrix4x4()
                input_ct.GetIJKToRASMatrix(matrix)
                label_map.SetIJKToRASMatrix(matrix)

        for rows, columns in ((64, 64), (65, 63), (66, 65)):
            array = np.zeros((4, rows, columns), np.int16)
            array[1:3, 10:20, 30:40] = -900
            array[:, :, -1] = -900      # Last column
            ct = self._createVolume(array, "ct", (0.7, 0.8, 2.5))
            ct.SetOrigin(100, 120, -300)
            labelmap = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode")
            Logic("CIP_Test").generatePartialLungLabelMap(ct, labelmap, "Fast")
            result = slicer.util.arrayFromVolume(labelmap)
            self.assertEqual(result.shape, array.shape)
            self.assertEqual(slicer.modules.volumes.logic().CheckForLabelVolumeValidity(ct, labelmap), "")
            # The object is in the same position (with the precision of a downsampled voxel)
            box = np.argwhere(result[1:3, :, :-3] > 0)
            for axis, (first, last) in enumerate(((0, 1), (10, 19), (30, 39))):
                self.assertLessEqual(abs(box[:, axis].min() - first), 1)
                self.assertLessEqual(abs(box[:, axis].max() - last), 1)
            self.assertEqual(len(slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")), 2)     # CT and labelmap. No temporary volumes
            slicer.mrmlScene.Clear(0)

    ########## Lung splitter
    def test_lungSplitter(self):
        """ The left/right and upper/lower labels are right for the 48 possible orientations of the volume """
        # LPS volume: x increases to the left, y to posterior, and z to superior
        array = np.zeros((12, 20, 24), np.uint16)
        array[1:10, 4:16, 2:10] = 1         # Right lung
        array[1:10, 4:16, 13:22] = 1        # Left lung
        array[10, 5, 5] = (4 << 8) + 28     # Another structure, with a type
        expected = array.copy()
        for first, (right, left) in ((1, (14, 11)), (5, (13, 10)), (8, (12, 9))):
            # The label of each slice depends on the volume of the previous slices (see LungSplitter)
            expected[first:10, 4:16, 2:10] = right
            expected[first:10, 4:16, 13:22] = left
        image = sitk.GetImageFromArray(array)
        image.SetSpacing((0.7, 0.8, 2.5))
        image.SetOrigin((-100, -120, -300))
        splitter = LungSplitter(split_thirds=True)
        np.testing.assert_array_equal(sitk.GetArrayFromImage(splitter.execute(image)), expected)

        orientations = 0
        for axes in ("LPS", "LSP", "PLS", "PSL", "SLP", "SPL"):
            for flips in range(8):
                code = "".join(c if not flips & (1 << i) else {"L": "R", "P": "A", "S": "I"}[c] for i, c in enumerate(axes))
                oriented = sitk.DICOMOrient(image, code)
                result = splitter.execute(oriented)
                self.assertEqual((result.GetSize(), result.GetOrigin(), result.GetSpacing(), result.GetDirection()),
                                 (oriented.GetSize(), oriented.GetOrigin(), oriented.GetSpacing(), oriented.GetDirection()))
                np.testing.assert_array_equal(sitk.GetArrayFromImage(sitk.DICOMOrient(result, "LPS")), expected, code)
                orientations += 1
        self.assertEqual(orientations, 48)
