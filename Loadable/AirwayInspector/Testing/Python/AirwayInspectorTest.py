import csv
import math
import os
import shutil
import tempfile
import unittest

import numpy as np
import slicer
import vtk
from vtk.util.numpy_support import vtk_to_numpy

FWHM, ZERO_CROSSING, PHASE_CONGRUENCY, PHASE_CONGRUENCY_MULTIPLE_KERNELS = range(4)


class AirwayInspectorTest(unittest.TestCase):
    """ Test of the measurement of airway walls with synthetic airways """

    # Center (IJK), inner radius and outer radius of the airways of the synthetic volume, in voxels
    AIRWAYS = (((30, 30, 8), 3., 5.), ((70, 60, 8), 5., 8.))

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp()
        self.logic = slicer.modules.airwayinspector.logic()
        self.widget = None

    def tearDown(self):
        if self.widget is not None:
            self.widget.setMRMLScene(None)
            self.widget.delete()
        slicer.mrmlScene.Clear(0)
        slicer.app.processEvents()
        shutil.rmtree(self.folder, ignore_errors=True)

    # ------------------------------------------------------------------ Helpers
    def createVolume(self, value=None):
        """ Volume with airways along the K axis, or with the same value in all the voxels """
        shape = (16, 90, 100)
        if value is None:
            j, i = np.meshgrid(np.arange(shape[1]), np.arange(shape[2]), indexing="ij")
            image = np.full(shape[1:], -870.)
            for center, inner, outer in self.AIRWAYS:
                r = np.hypot(i - center[0], j - center[1])
                image += 830. / (1. + np.exp((r - outer) / 0.25)) - 950. / (1. + np.exp((r - inner) / 0.25))
            array = np.repeat(image[np.newaxis], shape[0], axis=0).astype(np.int16)
        else:
            array = np.full(shape, value, np.int16)
        volumeNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "ct")
        slicer.util.updateVolumeFromArray(volumeNode, array)
        volumeNode.CreateDefaultDisplayNodes()
        volumeNode.SetOrigin(100., 80., -50.)
        volumeNode.SetIJKToRASDirections(-1, 0, 0, 0, -1, 0, 0, 0, 1)
        return volumeNode

    def addAirway(self, volumeNode, index=0, createSlice=True):
        ijkToRAS = vtk.vtkMatrix4x4()
        volumeNode.GetIJKToRASMatrix(ijkToRAS)
        ras = ijkToRAS.MultiplyPoint((*self.AIRWAYS[index][0], 1))
        airwayNode = self.logic.AddAirwayNode(volumeNode.GetID(), *ras[:3])
        if createSlice:
            self.logic.CreateAirwaySlice(airwayNode)
        return airwayNode

    def results(self, airwayNode, method):
        """ Mean of all the quantities, None if there are no results of the method """
        mean = airwayNode.GetMean(method)
        return None if mean is None else vtk_to_numpy(mean).ravel().tolist()

    def checkRadii(self, airwayNode, method, index):
        mean = self.results(airwayNode, method)
        self.assertAlmostEqual(mean[0], self.AIRWAYS[index][1], delta=0.3)
        self.assertAlmostEqual(mean[1], self.AIRWAYS[index][2], delta=0.3)

    def createWidget(self, volumeNode):
        self.widget = slicer.modules.airwayinspector.createNewWidgetRepresentation()
        self.widget.setMRMLScene(slicer.mrmlScene)
        self.child("InputVolumeComboBox").setCurrentNode(volumeNode)

    def child(self, name):
        return slicer.util.findChild(self.widget, name)

    def table(self):
        table = self.child("ReportTable")
        return [float(table.item(row, 0).text()) for row in range(table.rowCount) if table.item(row, 0) is not None]

    def csvRows(self):
        """ Name of the airway, method and mean inner radius of the rows of the CSV file """
        path = os.path.join(self.folder, "rows.csv")
        self.child("CSVFilePathEdit").setCurrentPath(path)
        self.child("WriteCSVFileButton").pressed()
        with open(path) as csvFile:
            return [(row[0], int(row[1]), float(row[2])) for row in list(csv.reader(csvFile))[1:]]

    def pressKey(self, sliceName, ras):
        """ Press the key that creates an airway in a point of a slice view """
        sliceView = slicer.app.layoutManager().sliceWidget(sliceName).sliceView()
        sliceNode = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNode" + sliceName)
        sliceNode.JumpSliceByCentering(*ras)
        rasToXY = vtk.vtkMatrix4x4()
        vtk.vtkMatrix4x4.Invert(sliceNode.GetXYToRAS(), rasToXY)
        x, y = rasToXY.MultiplyPoint((*ras, 1))[:2]
        interactor = sliceView.interactor()
        interactor.SetEventInformation(round(x), round(y), 0, 0, "a", 0, "a")
        interactor.InvokeEvent("KeyReleaseEvent")
        return self.child("AirwayComboBox").currentNode()

    # ------------------------------------------------------------------ Tests
    def test_1_wall(self):
        volumeNode = self.createVolume()
        airways = [self.addAirway(volumeNode, index) for index in range(2)]
        for index, airwayNode in enumerate(airways):
            for method in (FWHM, ZERO_CROSSING):
                self.logic.ComputeAirwayWall(airwayNode.GetAirwayImage(), airwayNode, method)
                self.checkRadii(airwayNode, method, index)
        # The analysis of the second airway does not touch the results of the first one
        for method in (FWHM, ZERO_CROSSING):
            self.checkRadii(airways[0], method, 0)
        # The input volume is not modified
        self.assertEqual(volumeNode.GetImageData().GetSpacing(), (1., 1., 1.))

    def test_2_arrayNames(self):
        airwayNode = self.addAirway(self.createVolume())
        self.logic.ComputeAirwayWall(airwayNode.GetAirwayImage(), airwayNode, ZERO_CROSSING)
        self.assertEqual([values.GetName() for values in (
            airwayNode.GetMean(1), airwayNode.GetStd(1), airwayNode.GetMin(1), airwayNode.GetMax(1), airwayNode.GetEllipse())],
            ["airwaymetrics-1-" + name for name in ("mean", "std", "min", "max", "ellips")])

    def test_3_missingData(self):
        # Nothing to analyze: no crash and no results
        self.assertIsNone(self.logic.CreateAirwaySlice(None))
        self.logic.ComputeCenter(None)
        self.logic.ComputeAirwayWall(None, None, FWHM)
        emptyVolume = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode")
        airwayNode = self.logic.AddAirwayNode(emptyVolume.GetID(), 0, 0, 0)
        self.assertIsNone(self.logic.CreateAirwaySlice(airwayNode))
        self.logic.ComputeAirwayWall(None, airwayNode, FWHM)
        self.assertIsNone(self.results(airwayNode, FWHM))
        volumeNode = self.createVolume()
        airwayNode = self.addAirway(volumeNode)
        slicer.mrmlScene.RemoveNode(volumeNode)
        self.assertIsNone(self.logic.CreateAirwaySlice(airwayNode))
        self.assertIsNone(self.logic.AddAirwayNode(None, 0, 0, 0))
        str(slicer.mrmlScene.CreateNodeByClass("vtkMRMLAirwayNode"))

    def test_4_scene(self):
        volumeNode = self.createVolume()
        airwayNode = self.addAirway(volumeNode)
        airwayNode.SetName("airway")
        airwayNode.SetXYZ(1, 2, 3)
        airwayNode.SetCenterXYZ(4, 5, 6)
        airwayNode.SetXAxis(.1, .2, .3)
        airwayNode.SetYAxis(.4, .5, .6)
        airwayNode.SetZAxis(.7, .8, .9)
        airwayNode.SetThreshold(-777)
        airwayNode.SetMethod(PHASE_CONGRUENCY)
        airwayNode.SetReformat(1)
        airwayNode.SetComputeCenter(0)
        airwayNode.SetReconstructionToSharp()
        airwayNode.SetAirwayImagePrefix('left "upper" lobe')
        path = os.path.join(self.folder, "scene.mrml")
        slicer.mrmlScene.SetURL(path)
        slicer.mrmlScene.Commit(path)
        slicer.mrmlScene.Clear(0)

        # Load the scene next to a volume that has taken the ID of the volume of the airway
        other = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "other")
        slicer.mrmlScene.SetURL(path)
        slicer.mrmlScene.Import()
        restored = slicer.util.getNode("airway")
        self.assertTrue(restored.IsA("vtkMRMLAirwayNode"))
        self.assertNotEqual(restored.GetVolumeNodeID(), other.GetID())
        self.assertEqual(slicer.mrmlScene.GetNodeByID(restored.GetVolumeNodeID()).GetName(), "ct")
        self.assertEqual(restored.GetXYZ(), (1, 2, 3))
        self.assertEqual(restored.GetCenterXYZ(), (4, 5, 6))
        self.assertEqual(restored.GetXAxis(), (.1, .2, .3))
        self.assertEqual(restored.GetYAxis(), (.4, .5, .6))
        self.assertEqual(restored.GetZAxis(), (.7, .8, .9))
        self.assertEqual(restored.GetThreshold(), -777)
        self.assertEqual(restored.GetMethod(), PHASE_CONGRUENCY)
        self.assertEqual((restored.GetReformat(), restored.GetComputeCenter(), restored.GetReconstruction()), (1, 0, 1))
        self.assertEqual(restored.GetAirwayImagePrefix(), 'left "upper" lobe')

        copy = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLAirwayNode")
        copy.Copy(restored)
        self.assertEqual(copy.GetVolumeNodeID(), restored.GetVolumeNodeID())
        self.assertEqual(copy.GetYAxis(), (.4, .5, .6))
        self.assertEqual(copy.GetAirwayImagePrefix(), 'left "upper" lobe')

    def test_5_oldScene(self):
        path = os.path.join(self.folder, "old.mrml")
        with open(path, "w") as scene:
            scene.write("""<MRML version="Slicer4">
<Volume id="vtkMRMLScalarVolumeNode1" name="ct"></Volume>
<Airway id="vtkMRMLAirwayNode1" name="airway" volumeNodeID="vtkMRMLScalarVolumeNode1" threshold="-860" xyz="1 2 3"
 centerxyz="4 5 6" xaxis="1 0 0" yaxis="0 1 1" zaxis="0 0 1" method="0" axisMode="0" reformat="1" computeCenter="1"
 refineCenter="0" airBaselineIntensity="-1024" segmentPercentage="0.5" resolution="0.1" reconstruction="0"
 airwayImagePrefix="prefix" saveAirwayImage="0"></Airway>
</MRML>""")
        slicer.mrmlScene.SetURL(path)
        slicer.mrmlScene.Connect()
        airwayNode = slicer.util.getNode("airway")
        self.assertEqual(airwayNode.GetNodeReference("inputVolume").GetName(), "ct")
        self.assertEqual((airwayNode.GetThreshold(), airwayNode.GetMethod(), airwayNode.GetReformat()), (-860, FWHM, 1))
        self.assertEqual(airwayNode.GetXYZ(), (1, 2, 3))
        self.assertEqual(airwayNode.GetAirwayImagePrefix(), "prefix")

    def test_6_failedAnalysis(self):
        """ An analysis that fails does not leave the results of another one """
        airwayNode = self.addAirway(self.createVolume())
        image = airwayNode.GetAirwayImage()
        self.assertTrue(self.logic.ComputeAirwayWall(image, airwayNode, ZERO_CROSSING))
        # The slice has only one component, so this method can not be used
        self.assertFalse(self.logic.ComputeAirwayWall(image, airwayNode, PHASE_CONGRUENCY_MULTIPLE_KERNELS))
        for getResult in (airwayNode.GetMean, airwayNode.GetStd, airwayNode.GetMin, airwayNode.GetMax,
                          airwayNode.GetEllipseInside, airwayNode.GetEllipseOutside):
            self.assertIsNotNone(getResult(ZERO_CROSSING))
            self.assertIsNone(getResult(PHASE_CONGRUENCY_MULTIPLE_KERNELS))
        self.checkRadii(airwayNode, ZERO_CROSSING, 0)

        # There is no wall in this image: there are no ellipses, instead of the previous ones
        emptyImage = vtk.vtkImageData()
        emptyImage.DeepCopy(image)
        emptyImage.GetPointData().GetScalars().Fill(-870)
        self.logic.ComputeAirwayWall(emptyImage, airwayNode, ZERO_CROSSING)
        self.assertIsNone(airwayNode.GetEllipseInside(ZERO_CROSSING))
        self.assertIsNone(airwayNode.GetEllipseOutside(ZERO_CROSSING))
        self.assertTrue(math.isnan(self.results(airwayNode, ZERO_CROSSING)[0]))

        # The volume is not in the scene any more
        slicer.mrmlScene.RemoveNode(slicer.util.getNode("ct"))
        self.assertFalse(self.logic.ComputeAirwayWall(image, airwayNode, ZERO_CROSSING))
        self.assertIsNone(self.results(airwayNode, ZERO_CROSSING))

    def test_7_contours(self):
        """ Each airway has its own contours """
        volumeNode = self.createVolume()
        airways = [self.addAirway(volumeNode, index) for index in range(2)]
        for airwayNode in airways:
            self.logic.ComputeAirwayWall(airwayNode.GetAirwayImage(), airwayNode, FWHM)
        for airwayNode, (center, inner, outer) in zip(airways, self.AIRWAYS):
            for ellipse, radius in ((airwayNode.GetEllipseInside(FWHM), inner), (airwayNode.GetEllipseOutside(FWHM), outer)):
                points = vtk_to_numpy(ellipse.GetInput().GetPoints().GetData())
                # The pixels of the slice are 0.1 voxels
                measured = np.hypot(*(points[:, :2] - 127.5).T).mean() * 0.1
                self.assertAlmostEqual(measured, radius, delta=0.4)

    def test_7_tuning(self):
        """ The phase congruency is tuned with the slice that is measured, and not with the last one that was created """
        volumeNode = self.createVolume()
        airwayNode = self.addAirway(volumeNode, 0)
        self.assertTrue(self.logic.ComputeAirwayWall(airwayNode.GetAirwayImage(), airwayNode, PHASE_CONGRUENCY))
        expected = self.results(airwayNode, PHASE_CONGRUENCY)
        other = self.addAirway(volumeNode, 1)
        self.assertTrue(self.logic.ComputeAirwayWall(airwayNode.GetAirwayImage(), airwayNode, PHASE_CONGRUENCY))
        self.assertEqual(self.results(airwayNode, PHASE_CONGRUENCY), expected)
        # The airways are different for this method, so the test can fail
        self.assertTrue(self.logic.ComputeAirwayWall(other.GetAirwayImage(), other, PHASE_CONGRUENCY))
        self.assertNotEqual(self.results(other, PHASE_CONGRUENCY), expected)

    @unittest.skipIf(slicer.app.layoutManager() is None, "The layout manager is needed")
    def test_8_widget(self):
        volumeNode = self.createVolume()
        self.createWidget(volumeNode)
        # No airway is selected
        self.child("AnalyzeButton").pressed()
        self.child("AnalyzeAllButton").pressed()

        airways = [self.addAirway(volumeNode, index, createSlice=False) for index in range(2)]
        selector = self.child("AirwayComboBox")
        self.child("ShowPolylineCheckBox").setChecked(True)
        selector.setCurrentNode(airways[0])
        self.assertEqual(self.child("MethodComboBox").currentIndex, ZERO_CROSSING)
        # As after a scene is loaded, the slice is created when it is needed
        self.child("AnalyzeButton").pressed()
        self.checkRadii(airways[0], ZERO_CROSSING, 0)
        self.child("ComputeAllMethodsCheckBox").setChecked(True)
        self.child("AnalyzeAllButton").pressed()
        for index, airwayNode in enumerate(airways):
            self.checkRadii(airwayNode, FWHM, index)
            self.checkRadii(airwayNode, ZERO_CROSSING, index)
            self.assertIsNotNone(self.results(airwayNode, PHASE_CONGRUENCY))
            self.assertIsNone(self.results(airwayNode, PHASE_CONGRUENCY_MULTIPLE_KERNELS))

        # Table of results
        path = os.path.join(self.folder, "airways.csv")
        self.child("CSVFilePathEdit").setCurrentPath(path)
        self.child("WriteCSVFileButton").pressed()
        with open(path) as csvFile:
            rows = list(csv.reader(csvFile))
        self.assertEqual([row[:2] for row in rows[1:]],
                         [[airwayNode.GetName(), str(method)] for airwayNode in airways for method in range(3)])
        self.assertEqual({len(row) for row in rows}, {2 + 21 * 4})
        self.assertAlmostEqual(float(rows[1][2]), self.results(airways[0], FWHM)[0], places=4)

        # Image of the slice
        self.child("OutputDirectoryButton").directory = self.folder
        self.child("FilePrefixLineEdit").text = "test"
        self.child("WriteAirwaysCheckBox").setChecked(True)
        self.child("AnalyzeAllButton").pressed()
        for airwayNode in airways:
            self.assertGreater(os.path.getsize(os.path.join(self.folder, "test_" + airwayNode.GetName() + ".png")), 0)
        self.child("WriteAirwaysCheckBox").setChecked(False)

        # The volume is removed
        slicer.mrmlScene.RemoveNode(volumeNode)
        self.child("AnalyzeAllButton").pressed()
        self.assertIsNone(self.results(airways[0], ZERO_CROSSING))

    @unittest.skipIf(slicer.app.layoutManager() is None, "The layout manager is needed")
    def test_9_report(self):
        """ The table shows the results of the selected airway and method """
        volumeNode = self.createVolume()
        self.createWidget(volumeNode)
        airways = [self.addAirway(volumeNode, index) for index in range(2)]
        selector = self.child("AirwayComboBox")
        selector.setCurrentNode(airways[0])
        self.child("AnalyzeButton").pressed()
        self.assertEqual(len(self.table()), 21)
        self.assertAlmostEqual(self.table()[0], self.results(airways[0], ZERO_CROSSING)[0], places=4)
        # Without results
        selector.setCurrentNode(airways[1])
        self.assertEqual(self.table(), [])
        self.child("AnalyzeButton").pressed()
        self.assertAlmostEqual(self.table()[0], self.results(airways[1], ZERO_CROSSING)[0], places=4)
        self.child("MethodComboBox").setCurrentIndex(FWHM)
        self.assertEqual(self.table(), [])
        self.child("MethodComboBox").setCurrentIndex(ZERO_CROSSING)
        self.assertEqual(len(self.table()), 21)
        self.assertEqual(self.child("ReportTable").horizontalHeaderItem(0).text(), "Mean")
        selector.setCurrentNode(None)
        self.assertEqual(self.table(), [])

    @unittest.skipIf(slicer.app.layoutManager() is None, "The layout manager is needed")
    def test_9_settings(self):
        """ The results that were measured with other settings are removed """
        volumeNode = self.createVolume()
        self.createWidget(volumeNode)
        airways = [self.addAirway(volumeNode, index) for index in range(2)]
        self.child("DetectAutomaticallyCheckBox").setChecked(False)
        self.child("ComputeAllMethodsCheckBox").setChecked(True)
        self.child("AirwayComboBox").setCurrentNode(airways[1])
        self.child("AnalyzeButton").pressed()
        self.child("AirwayComboBox").setCurrentNode(airways[0])
        otherRows = [row for row in self.csvRows() if row[0] == airways[1].GetName()]
        self.assertEqual(len(otherRows), 3)

        def toggle(name):
            self.child(name).setChecked(not self.child(name).checked)

        for change in (lambda: toggle("ReformatCheckBox"), lambda: toggle("ComputeCenterCheckBox"),
                       lambda: toggle("RefineCenterCheckBox"), lambda: self.child("ThresholdSpinBox").setValue(-800)):
            self.child("AnalyzeButton").pressed()
            self.assertEqual(len(self.table()), 21)
            self.assertEqual(len(self.csvRows()), 6)
            change()
            self.assertEqual(self.table(), [])
            for method in range(4):
                self.assertIsNone(self.results(airways[0], method))
                self.assertIsNone(airways[0].GetEllipseInside(method))
                self.assertIsNone(airways[0].GetEllipseOutside(method))
            # The other airway was not changed
            self.assertEqual(self.csvRows(), otherRows)

        # Selecting an airway that has other settings does not remove its results
        self.child("AirwayComboBox").setCurrentNode(airways[1])
        self.assertEqual(len(self.table()), 21)
        self.assertEqual(self.csvRows(), otherRows)
        self.child("AirwayComboBox").setCurrentNode(airways[0])
        self.assertEqual(self.csvRows(), otherRows)
        # The results are measured with the new settings
        self.child("DetectAutomaticallyCheckBox").setChecked(True)
        toggle("ReformatCheckBox")
        self.assertEqual(len(self.table()), 21)
        self.assertAlmostEqual(self.table()[0], self.results(airways[0], airways[0].GetMethod())[0], places=4)

    @unittest.skipIf(slicer.app.layoutManager() is None, "The layout manager is needed")
    def test_9_settingsOfAllAirways(self):
        """ "Analyze all" measures all the airways with the settings of the panel """
        volumeNode = self.createVolume()
        self.createWidget(volumeNode)
        self.child("DetectAutomaticallyCheckBox").setChecked(False)

        def addAirway():
            # The point is not in the center of the airway, so the results depend on the settings
            airwayNode = self.addAirway(volumeNode, 1, createSlice=False)
            x, y, z = airwayNode.GetXYZ()
            airwayNode.SetXYZ(x + 1.5, y, z)
            return airwayNode

        expected = addAirway()
        expected.SetComputeCenter(0)
        expected.SetRefineCenter(0)
        self.logic.CreateAirwaySlice(expected)
        self.logic.ComputeAirwayWall(expected.GetAirwayImage(), expected, FWHM)

        # The slice of this airway was created with other settings
        airwayNode = addAirway()
        self.logic.CreateAirwaySlice(airwayNode)
        self.child("AirwayComboBox").setCurrentNode(expected)
        self.child("MethodComboBox").setCurrentIndex(FWHM)
        self.child("AnalyzeAllButton").pressed()
        self.assertEqual((airwayNode.GetComputeCenter(), airwayNode.GetRefineCenter()), (0, 0))
        self.assertEqual(airwayNode.GetCenterXYZ(), expected.GetCenterXYZ())
        self.assertEqual(self.results(airwayNode, FWHM), self.results(expected, FWHM))

    @unittest.skipIf(slicer.app.layoutManager() is None, "The layout manager is needed")
    def test_10_pickAirway(self):
        """ The key creates the airway in the point of the mouse, in any slice view """
        volumeNode = self.createVolume()
        self.createWidget(volumeNode)
        slicer.app.layoutManager().setLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)
        slicer.app.processEvents()
        ijkToRAS = vtk.vtkMatrix4x4()
        volumeNode.GetIJKToRASMatrix(ijkToRAS)
        ras = ijkToRAS.MultiplyPoint((*self.AIRWAYS[1][0], 1))[:3]
        self.child("DetectAutomaticallyCheckBox").setChecked(True)
        for number, sliceName in enumerate(("Red", "Yellow", "Green")):
            sliceNode = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNode" + sliceName)
            sliceNode.SetFieldOfView(100, 100, 1)
            airwayNode = self.pressKey(sliceName, ras)
            # Only one airway is created, in the right place
            self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLAirwayNode"), number + 1)
            for measured, expected in zip(airwayNode.GetXYZ(), ras):
                self.assertAlmostEqual(measured, expected, delta=1.)
            self.checkRadii(airwayNode, self.child("MethodComboBox").currentIndex, 1)
