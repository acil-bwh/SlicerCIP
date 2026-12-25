import os, sys
import unittest
import numpy as np
import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *
import logging

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.ui import MIPViewerWidget

#
# CIP_MIPViewer
#
class CIP_MIPViewer(ScriptedLoadableModule):
    """Uses ScriptedLoadableModule base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "MIP viewer"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory", "Brigham and Women's Hospital"]
        self.parent.helpText = """Viewer that implements some proyection operations, such as MIP, MinIP and Median<br>
        A quick tutorial of the module can be found <a href='https://chestimagingplatform.org/files/chestimagingplatform/files/mip_viewer.pdf'>here</a>"""
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText

#
# CIP_MIPViewerWidget
#
class CIP_MIPViewerWidget(ScriptedLoadableModuleWidget, object):
    """Uses ScriptedLoadableModuleWidget base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """
    # def __init__(self, parent):
    #     ScriptedLoadableModuleWidget.__init__(self, parent)
    #     self.fullModeOn = True
    #     self.currentLayout = self.LAYOUT_DEFAULT


    def setup(self):
        """This is called one time when the module GUI is initialized
        """
        ScriptedLoadableModuleWidget.setup(self)

        # Just create a container for the widget
        mainAreaCollapsibleButton = ctk.ctkCollapsibleButton()
        mainAreaCollapsibleButton.text = "Main parameters"
        self.layout.addWidget(mainAreaCollapsibleButton)
        self.mainAreaLayout = qt.QVBoxLayout(mainAreaCollapsibleButton)

        # self.viewer = MIPViewerWidget(mainAreaCollapsibleButton)
        self.viewer = MIPViewerWidget(mainAreaCollapsibleButton, MIPViewerWidget.CONTEXT_UNKNOWN)
        self.viewer.setup()
        # self.viewer.activateEnhacedVisualization(True)
        self.layout.addStretch(1)

    def enter(self):
        """This is invoked every time that we select this module as the active module in Slicer (not only the first time)"""
        self.viewer.enter()

    def exit(self):
        """This is invoked every time that we switch to another module (not only when Slicer is closed).
        The views are restored, and the projection is applied again when the user comes back"""
        self.viewer.exit()

    def cleanup(self):
        """This is invoked as a destructor of the GUI when the module is no longer going to be used"""
        self.viewer.cleanup()


class CIP_MIPViewerTest(ScriptedLoadableModuleTest):
    """ Tests of the module with a synthetic volume. The operations of the viewer are also tested in CIP_ """
    MIP_THICKNESS = 20      # mm

    def setUp(self):
        """ Do whatever is needed to reset the state - typically a scene clear will be enough.
        """
        slicer.mrmlScene.Clear(0)
        self.skipped = []
        if slicer.app.layoutManager() is None:
            raise unittest.SkipTest("CIP_MIPViewer needs the main window")
        slicer.util.selectModule("Welcome")
        SlicerUtil.changeLayoutToFourUp()

    def tearDown(self):
        slicer.util.selectModule("Welcome")
        slicer.mrmlScene.Clear(0)

    def runTest(self):
        """Run as few or as many tests as needed here.
        """
        for name in sorted(name for name in dir(self) if name.startswith("test_")):
            self.delayDisplay("Starting {}".format(name), 50)
            self.setUp()
            try:
                getattr(self, name)()
            finally:
                self.tearDown()
        self.delayDisplay("All the tests of CIP_MIPViewer passed", 50)

    def _createVolume(self):
        """ Volume with a spacing of 2 mm in S, and one bright voxel 8 mm above the central slice and another one 14 mm below it """
        array = np.zeros((40, 32, 32), np.int16)
        array[24, 16, 16] = 100
        array[13, 16, 16] = 1000
        volume = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", "ct")
        slicer.util.updateVolumeFromArray(volume, array)
        volume.SetSpacing(2, 2, 2)
        volume.CreateDefaultDisplayNodes()
        volume.GetDisplayNode().SetInterpolate(False)
        SlicerUtil.setActiveVolumeIds(volume.GetID())
        SlicerUtil.centerAllVolumes()
        self._getRedSliceNode().SetSliceOffset(40)
        return volume

    @staticmethod
    def _getRedSliceNode():
        return slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeRed")

    @staticmethod
    def _getRedMaximum():
        """ Maximum of the values that are displayed in the red window """
        slicer.app.processEvents()
        reslice = slicer.app.layoutManager().sliceWidget("Red").sliceLogic().GetBackgroundLayer().GetReslice()
        reslice.Update()
        return reslice.GetOutput().GetScalarRange()[1]

    def _openWithMIP(self):
        """ Open the module and display a MIP of 20 mm in one window
        @return: MIPViewerWidget
        """
        slicer.util.selectModule("CIP_MIPViewer")
        viewer = slicer.modules.CIP_MIPViewerWidget.viewer
        viewer.setCurrentSpacingInMm(viewer.OPERATION_MIP, self.MIP_THICKNESS)
        viewer.singleSlideViewButton.click()
        return viewer

    def test_projection(self):
        """ The MIP displays the maximum of the voxels that are inside of the slab: 10 mm in each direction """
        self._createVolume()
        self.assertEqual(self._getRedMaximum(), 0)
        viewer = self._openWithMIP()
        self.assertTrue(viewer.isActive)
        self.assertEqual(self._getRedMaximum(), 100)
        viewer.setCurrentSpacingInMm(viewer.OPERATION_MIP, 40)
        self.assertEqual(self._getRedMaximum(), 1000)
        viewer.setCurrentSpacingInMm(viewer.OPERATION_MIP, 10)
        self.assertEqual(self._getRedMaximum(), 0)

    def test_enterExit(self):
        """ The views of the user are restored when leaving the module, and the projection when coming back """
        self._createVolume()
        layoutManager = slicer.app.layoutManager()
        crosshairNode = slicer.mrmlScene.GetFirstNodeByClass("vtkMRMLCrosshairNode")
        crosshairNode.SetCrosshairMode(0)
        layout = layoutManager.layout
        self._openWithMIP()
        self.assertNotEqual(layoutManager.layout, layout)
        self.assertEqual(crosshairNode.GetCrosshairMode(), 1)

        slicer.util.selectModule("Welcome")
        self.assertEqual(layoutManager.layout, layout)
        self.assertEqual(crosshairNode.GetCrosshairMode(), 0)
        self.assertFalse(self._getRedSliceNode().GetSlabReconstructionEnabled())
        self.assertAlmostEqual(self._getRedSliceNode().GetSliceOffset(), 40)
        self.assertEqual(self._getRedMaximum(), 0)

        slicer.util.selectModule("CIP_MIPViewer")
        self.assertTrue(self._getRedSliceNode().GetSlabReconstructionEnabled())
        self.assertEqual(self._getRedMaximum(), 100)

    def test_reload(self):
        """ Reload the module while it is displaying a projection """
        self._createVolume()
        viewer = self._openWithMIP()
        self.assertEqual(self._getRedMaximum(), 100)
        slicer.util.reloadScriptedModule("CIP_MIPViewer")
        self.assertIsNot(slicer.modules.CIP_MIPViewerWidget.viewer, viewer)
        self.assertFalse(viewer.isActive)
        self.assertFalse(self._getRedSliceNode().GetSlabReconstructionEnabled())
        self.assertEqual(self._getRedMaximum(), 0)
        self._openWithMIP()
        self.assertEqual(self._getRedMaximum(), 100)

    def test_sceneClosed(self):
        """ Close the scene while the module is displaying a projection, and use it with another volume """
        self._createVolume()
        viewer = self._openWithMIP()
        slicer.mrmlScene.Clear(0)
        slicer.app.processEvents()
        viewer.resetViewButton.click()
        self.assertFalse(viewer.isActive)
        self._createVolume()
        self.assertEqual(self._getRedMaximum(), 0)
        self._openWithMIP()
        self.assertEqual(self._getRedMaximum(), 100)

    def test_withoutVolume(self):
        """ The buttons do not fail when there is not any volume """
        slicer.util.selectModule("CIP_MIPViewer")
        viewer = slicer.modules.CIP_MIPViewerWidget.viewer
        for button in (viewer.singleSlideViewButton, viewer.sideBySideViewButton, viewer.threeOverThreeViewButton,
                       viewer.maxMinCompareViewButton, viewer.resetViewButton):
            button.click()
        self.assertFalse(viewer.isActive)
