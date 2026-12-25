'''Calibrate a CT from the mean value of an area with air and an area with blood, which are marked by the user.
First version: Jorge Onieva (ACIL, jonieva@bwh.harvard.edu). 11/2014'''

import os
import shutil
import tempfile
import unittest.mock

import qt, ctk, slicer
import numpy as np

from slicer.ScriptedLoadableModule import *

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.ui import LabelmapSegmentEditor, PreProcessingLogic
from slicer.util import VTKObservationMixin


class CIP_Calibration(ScriptedLoadableModule):
    """Module to calibrate a scan with air and blood"""

    def __init__(self, parent):
        """Constructor for main class"""
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "Calibration"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory", "Brigham and Women's Hospital"]
        self.parent.helpText = "Calibrate a scan with air and blood"
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText

#
# CIP_CalibrationWidget
#
class CIP_CalibrationWidget(ScriptedLoadableModuleWidget,VTKObservationMixin):
    """GUI object"""
    def __init__(self, parent):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        # needed for event observation:
        VTKObservationMixin.__init__(self)  
        self.logic = None
        self.editor = None
        self.inputVolume = None             # Volume whose air and blood are being marked
        self.outputSegmentation = None      # Air and blood of inputVolume
        self.isActive = False               # The user is in the module
        self.isSelectionLost = False        # The volume selector was empty for a moment

    ################
    # Main methods
    ################
    def setup(self):
        """Init the widget """
        ScriptedLoadableModuleWidget.setup(self) 

        # creale logic 
        self.logic = CIP_CalibrationLogic()

        ##########
        # Main area
        self.mainAreaCollapsibleButton = ctk.ctkCollapsibleButton()
        self.mainAreaCollapsibleButton.text = "Main area"
        #self.layout.addWidget(self.mainAreaCollapsibleButton, SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.layout.addWidget(self.mainAreaCollapsibleButton)
        self.mainLayout = qt.QFormLayout(self.mainAreaCollapsibleButton)

        # Node selector
        volumeLabel = qt.QLabel("Active volume: ")
        volumeLabel.setStyleSheet("margin-left:5px")

        self.volumeSelector = slicer.qMRMLNodeComboBox()
        self.volumeSelector.nodeTypes = ["vtkMRMLScalarVolumeNode"]
        self.volumeSelector.selectNodeUponCreation = True
        self.volumeSelector.autoFillBackground = True
        self.volumeSelector.addEnabled = False
        self.volumeSelector.noneEnabled = False
        self.volumeSelector.removeEnabled = False
        self.volumeSelector.showHidden = False
        self.volumeSelector.showChildNodeTypes = False
        self.volumeSelector.setMRMLScene(slicer.mrmlScene)
        self.volumeSelector.setMinimumWidth(150)
        self.mainLayout.addRow(volumeLabel, self.volumeSelector)
        self.volumeSelector.connect('currentNodeChanged(vtkMRMLNode*)', self._onMainVolumeChanged_)

        lb = qt.QLabel("Click to select the calibration type and, if needed, modify the HU value expected for that area")
        lb.setStyleSheet("margin:10px 0 10px 5px")
        self.mainLayout.addRow(lb)

        self.typeRadioButtonGroup = qt.QButtonGroup()
        self.typeRadioButtonGroup.connect("buttonClicked (QAbstractButton*)", self.__onTypeRadioButtonClicked__)
        self.rbAir = qt.QRadioButton("Air")
        self.rbAir.setStyleSheet("margin-left:10px; margin-top: 5px")
        self.typeRadioButtonGroup.addButton(self.rbAir, CIP_CalibrationLogic.AIR_LABEL)

        self.txtAir = qt.QLineEdit()
        self.txtAir.setText("-1000")
        self.txtAir.setFixedWidth(80)
        self.txtAir.setValidator(qt.QIntValidator())
        self.mainLayout.addRow(self.rbAir, self.txtAir)
        self.rbAir.setChecked(True)

        self.rbBlood = qt.QRadioButton("Blood")
        self.rbBlood.setStyleSheet("margin-left:10px; margin-top: 5px")
        self.typeRadioButtonGroup.addButton(self.rbBlood, CIP_CalibrationLogic.BLOOD_LABEL)

        self.txtBlood = qt.QLineEdit()
        self.txtBlood.setText("50")
        self.txtBlood.setFixedWidth(80)
        self.txtBlood.setValidator(qt.QIntValidator())
        self.mainLayout.addRow(self.rbBlood, self.txtBlood)

        # Create the standard segment editor widget
        self._createSegmentEditorWidget_()

        # Calibrate button
        self.calibrateButton = ctk.ctkPushButton()
        self.calibrateButton.setText("Calibrate")
        self.calibrateButton.setIcon(qt.QIcon("{0}/scale.png".format(SlicerUtil.CIP_ICON_DIR)))
        self.calibrateButton.setIconSize(qt.QSize(20, 20))
        #self.calibrateButton.setFixedWidth(135)
        self.layout.addWidget(self.calibrateButton)
        self.calibrateButton.connect('clicked()', self._onCalibrateButtonClicked_)

        # Reset button
        self.resetButton = ctk.ctkPushButton()
        self.resetButton.setText("Reset")
        self.resetButton.toolTip = "Reset module: Create new empty region segments and reset all parameters."
        self.layout.addWidget(self.resetButton)
        self.resetButton.connect('clicked()', self._onResetButtonClicked_)

        # Add stretch to align the calibrate button and the layout to the top 
        self.layout.addStretch()

        # Connect observers to scene events
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.StartCloseEvent, self.onSceneStartClose)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndCloseEvent, self.onSceneEndClose)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndImportEvent, self.onSceneEndImport)

        self._updateButtons_()
        if getattr(self.parent, "isEntered", False):
            # The module was reloaded while the user was using it
            self.enter()

    def _createSegmentEditorWidget_(self):
        """Create and initialize a customize Slicer Editor which contains just some the tools that we need for the segmentation"""
        # Segment editor area
        self.segmentEditorAreaCollapsibleButton = ctk.ctkCollapsibleButton()
        self.segmentEditorAreaCollapsibleButton.text = "Segment editor"
        self.layout.addWidget(self.segmentEditorAreaCollapsibleButton, SlicerUtil.ALIGNMENT_VERTICAL_TOP)

        self.editor = LabelmapSegmentEditor(self.segmentEditorAreaCollapsibleButton, self.moduleName, ['Paint', 'Draw', 'Erase', 'Scissors'])
        self.editor.addObservable(self.editor.EVENT_LABEL_SELECTED, self._onLabelSelected_)
        for className, name in (('ctkMenuButton', 'Show3DButton'), ('QPushButton', 'AddSegmentButton'),
                                ('QPushButton', 'RemoveSegmentButton')):
            button = self.editor.widget.findChild(className, name)
            if button:
                button.hide()

    def _updateButtons_(self):
        """ It is not possible to do anything without a volume """
        enabled = self.outputSegmentation is not None
        self.calibrateButton.enabled = enabled
        self.calibrateButton.toolTip = "Create a calibrated copy of the volume" if enabled else "Please load a volume first"
        self.resetButton.enabled = enabled
        self.segmentEditorAreaCollapsibleButton.enabled = enabled

    def _updateSegmentation_(self):
        """ Get ready to mark the air and the blood of the selected volume. The current marks are kept if the volume has not changed.
        Nothing is done while the user is in another module """
        if not self.isActive or slicer.mrmlScene.IsClosing() or slicer.mrmlScene.IsImporting():
            return
        volumeNode = self.volumeSelector.currentNode()
        if volumeNode is not None and volumeNode.GetImageData() is None:
            # The volume was added to the scene before its data. Wait for them
            if not self.hasObserver(volumeNode, volumeNode.ImageDataModifiedEvent, self._onImageDataModified_):
                self.addObserver(volumeNode, volumeNode.ImageDataModifiedEvent, self._onImageDataModified_)
            volumeNode = None

        segmentation = self.outputSegmentation
        if volumeNode is None or volumeNode != self.inputVolume or segmentation is None or segmentation.GetScene() is None:
            self.removeOutputSegmentation()
            self.inputVolume = volumeNode
            if volumeNode is not None:
                self._createSegmentation_()
                slicer.app.applicationLogic().FitSliceToAll()
        elif self.editor.segmentationNode != segmentation:
            # The editor loses the segmentation when a scene is added to the current one. Continue with the same marks
            label = self.typeRadioButtonGroup.checkedId()
            self.editor.editSegmentation(segmentation)
            self.editor.selectLabel(label)

        if self.outputSegmentation is not None:
            # Set paint effect
            self.editor.setActiveEffect("Paint")
            effect = self.editor.widget.activeEffect()
            if effect:
                effect.setParameter("BrushRelativeDiameter","1")
        self._updateButtons_()

    def _createSegmentation_(self):
        """ Create the segments of air and blood, without any voxel """
        self.editor.setSourceVolume(self.inputVolume)
        self.outputSegmentation = self.editor.loadLabelmap()
        self.outputSegmentation.SetName(self.inputVolume.GetName() + " Lung Calibration")
        segmentationDisplayNode = self.outputSegmentation.GetDisplayNode()
        segmentationDisplayNode.SetOpacity2DFill(0.5)
        segmentationDisplayNode.SetOpacity2DOutline(0.2)

        for label, name, color in ((CIP_CalibrationLogic.AIR_LABEL, "Air", (0, 1.0, 0)),
                                   (CIP_CalibrationLogic.BLOOD_LABEL, "Blood", (1.0, 0, 0))):
            segment = self.outputSegmentation.GetSegmentation().GetSegment(self.editor.addLabel(label))
            segment.SetName(name)
            segment.SetColor(color)
        self.editor.selectLabel(self.typeRadioButtonGroup.checkedId())

    def removeOutputSegmentation(self):
        """remove the output segmentation node """
        self.editor.setActiveEffect(None)
        self.editor.widget.setSegmentationNode(None)
        if self.outputSegmentation is not None and self.outputSegmentation.GetScene() is not None:
            slicer.mrmlScene.RemoveNode(self.outputSegmentation)
        self.outputSegmentation = None

    #########
    # Events
    #########
    def _onMainVolumeChanged_(self, newVolumeNode):
        """ A volume was changed in the main volume selector
        :param newVolumeNode:
        :return:
        """
        if newVolumeNode is None:
            self.isSelectionLost = True
        # The selector may be updating its list of nodes. Slicer crashes if the scene is modified before it finishes, so do it later
        qt.QTimer.singleShot(0, self._updateSelection_)

    def _updateSelection_(self):
        """ Get ready to mark the volume that is selected, once the selector and the scene have been updated """
        if slicer.mrmlScene.IsImporting():
            # It will be called again when the scene has been loaded
            return
        if self.isSelectionLost:
            self.isSelectionLost = False
            if self.inputVolume is not None and self.inputVolume.GetScene() is not None:
                # When a scene is added to the current one, the selector is reset and it jumps to the first volume
                self.volumeSelector.setCurrentNode(self.inputVolume)
        self._updateSegmentation_()

    def _onImageDataModified_(self, volumeNode, event):
        """ The data of a volume that was empty are available """
        if volumeNode.GetImageData() is not None:
            self.removeObserver(volumeNode, volumeNode.ImageDataModifiedEvent, self._onImageDataModified_)
            # The spacing, the origin, etc. may not have been set yet
            qt.QTimer.singleShot(0, self._updateSegmentation_)

    def _onCalibrateButtonClicked_(self):
        """ The calibrate button has been pressed"""
        try:
            airValue, bloodValue = int(self.txtAir.text), int(self.txtBlood.text)
        except ValueError:
            slicer.util.warningDisplay("Please type the HU values that are expected for the air and the blood")
            return

        labelmapNode = None
        try:
            labelmapNode = self.editor.exportLabelmap()
            calibratedNode = self.logic.calibrate(self.inputVolume, labelmapNode, airValue, bloodValue)
        except ValueError as ex:
            slicer.util.warningDisplay(str(ex))
            return
        finally:
            if labelmapNode is not None:
                slicer.mrmlScene.RemoveNode(labelmapNode.GetDisplayNode())
                slicer.mrmlScene.RemoveNode(labelmapNode)
        slicer.util.setSliceViewerLayers(background=calibratedNode)
        slicer.util.infoDisplay("Calibration completed. The result is the volume {}. The original volume was not modified"
                                .format(calibratedNode.GetName()))

    def _onResetButtonClicked_(self):
        """ The reset button has been pressed"""
        self.removeOutputSegmentation()
        self._updateSegmentation_()
        self.txtAir.setText("-1000")
        self.txtBlood.setText("50")

        slicer.util.infoDisplay("Module reset complete.")

    def __onTypeRadioButtonClicked__(self, button):
        """ One of the radio buttons has been pressed
        :param button:
        :return:
        """
        if self.outputSegmentation is not None:
            self.editor.selectLabel(self.typeRadioButtonGroup.id(button))

    def _onLabelSelected_(self, label):
        """ A segment was selected in the editor """
        button = self.typeRadioButtonGroup.button(label) if label is not None else None
        if button:
            button.setChecked(True)

    def enter(self):
        """Method that is invoked when we switch to the module in slicer user interface"""
        self.isActive = True
        self.editor.enter()
        self._updateSegmentation_()

    def exit(self):
        """
        Called each time the user opens a different module.
        """
        self.isActive = False
        self.editor.exit()

    def onSceneStartClose(self, caller, event):
        """
        Called just before the scene is closed.
        """
        # The scene removes the nodes. The editor must not be using them
        self.editor.setActiveEffect(None)
        self.editor.widget.setSegmentationNode(None)
        self.inputVolume = None
        self.outputSegmentation = None

    def onSceneEndClose(self, caller, event):
        """
        Called just after the scene is closed.
        """
        self._updateSegmentation_()
        self._updateButtons_()

    def onSceneEndImport(self, caller, event):
        """
        Called when a scene has been imported.
        """
        qt.QTimer.singleShot(0, self._updateSelection_)

    def cleanup(self):
        """
        Called when the application closes and the module widget is destroyed.
        """
        self.removeObservers()
        self.volumeSelector.disconnect('currentNodeChanged(vtkMRMLNode*)', self._onMainVolumeChanged_)
        self.isActive = False
        self.isSelectionLost = False
        self.removeOutputSegmentation()
        self.inputVolume = None
        self.editor.removeAllObservables()
        self.editor.cleanup()

# CIP_CalibrationLogic
# This class makes all the operations not related with the user interface (download and handle volumes, etc.)
#
class CIP_CalibrationLogic(ScriptedLoadableModuleLogic):
    # Values of the labelmap
    AIR_LABEL = 1
    BLOOD_LABEL = 2

    # Attributes of a calibrated volume. Calibrated value = gain * original value + offset
    GAIN_ATTRIBUTE = "CIP.CalibrationGain"
    OFFSET_ATTRIBUTE = "CIP.CalibrationOffset"
    # Reference from a calibrated volume to the original one
    SOURCE_REFERENCE_ROLE = "CIP.CalibrationSource"

    def __init__(self):
        """Constructor. """
        ScriptedLoadableModuleLogic.__init__(self)

    def calibrate(self, scalarNode, labelmapNode, air_output, blood_output):
        """
        Calibrate the volume. Take the mean value of each region marked and rescale the volume to the values
        specified by air_output and blood_output. The result is a new volume, with the gain and the offset in its attributes
        @param scalarNode: MRML Scalar node to be calibrated. It is not modified
        @param labelmapNode: MRML labelmap node
        @param air_output: value expected for air
        @param blood_output: value expected for blood
        @return: calibrated volume. A ValueError with a message for the user is raised if it is not possible to calibrate
        """
        s = slicer.util.arrayFromVolume(scalarNode)
        lm = slicer.util.arrayFromVolume(labelmapNode)

        mask = lm == self.AIR_LABEL
        if not np.any(mask):
            raise ValueError("Please mark some area corresponding to air in the volume")
        air_input = np.mean(s[mask])

        mask = lm == self.BLOOD_LABEL
        if not np.any(mask):
            raise ValueError("Please mark some area corresponding to blood in the volume")
        blood_input = np.mean(s[mask])

        # Find the line that passes through these points
        d = float(blood_input - air_input)
        if d <= 0 or blood_output <= air_output:
            raise ValueError("The volume cannot be calibrated because the value of the blood must be higher than the value of the air.\n"
                             "Mean of the area marked as air: {:.1f} (expected: {}). Mean of the area marked as blood: {:.1f} (expected: {})"
                             .format(air_input, air_output, blood_input, blood_output))
        m = (blood_output - air_output) / d
        b = air_output - (m * air_input)

        # Adjust the CT
        a2 = s * m + b
        # The values that do not fit in the type of the CT (ex: metal) are set to the limit
        limits = np.iinfo(np.int16)
        # KNOWN ISSUE (see Docs/KnownIssues.md): the values are truncated towards zero, not rounded
        a2 = np.clip(a2, limits.min, limits.max).astype(np.int16)
        name = slicer.mrmlScene.GenerateUniqueName("{}_calibrated".format(scalarNode.GetName()))
        calibratedNode = SlicerUtil.cloneVolume(scalarNode, name)
        slicer.util.updateVolumeFromArray(calibratedNode, a2)
        calibratedNode.SetAttribute(self.GAIN_ATTRIBUTE, repr(float(m)))
        calibratedNode.SetAttribute(self.OFFSET_ATTRIBUTE, repr(float(b)))
        calibratedNode.SetNodeReferenceID(self.SOURCE_REFERENCE_ROLE, scalarNode.GetID())
        # If the CT was filtered, the filters must not be applied to the volume without calibration
        calibratedNode.RemoveNodeReferenceIDs(PreProcessingLogic.ORIGINAL_CT_REFERENCE_ROLE)
        return calibratedNode

#
# CIP_CalibrationTest
#
class CIP_CalibrationTest(ScriptedLoadableModuleTest):
    """ Self test of the module. It uses synthetic data only """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.skipped = []   # Tests that could not be run, and the reason. It is displayed by Testing/run_tests_in_slicer.py

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.panel = None
        self.widget = None

    def tearDown(self):
        if self.widget is not None:
            self.widget.cleanup()
            self.panel.deleteLater()
        slicer.mrmlScene.Clear(0)

    ########## Synthetic data
    def _createWidget(self):
        """ Panel for the test. The one of the user is not modified """
        self.panel = slicer.qMRMLWidget()
        self.panel.setLayout(qt.QVBoxLayout())
        self.panel.setMRMLScene(slicer.mrmlScene)
        self.widget = CIP_CalibrationWidget(self.panel)
        self.widget.setup()
        return self.widget

    def _getMasks(self):
        """ Areas marked as air and blood """
        air, blood = np.zeros((6, 8, 10), bool), np.zeros((6, 8, 10), bool)
        air[1:3, 1:3, 1:5] = True
        blood[3:5, 4:7, 5:9] = True
        return air, blood

    def _getArray(self, airValue=-950, bloodValue=100):
        air, blood = self._getMasks()
        array = np.full(air.shape, -425, np.int16)
        # The mean is airValue
        array[air] = airValue + 10
        array[1, 1:3, 1:5] = airValue - 10
        array[blood] = bloodValue
        return array

    def _createVolume(self, name, array):
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", name)
        slicer.util.updateVolumeFromArray(node, array)
        node.SetSpacing(0.7, 0.8, 1.5)
        node.SetOrigin(10, 20, 30)
        node.CreateDefaultDisplayNodes()
        slicer.app.processEvents()
        return node

    def _createLabelmap(self):
        air, blood = self._getMasks()
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", "lm")
        slicer.util.updateVolumeFromArray(node, (air * 1 + blood * 2).astype(np.int16))
        return node

    def _paint(self, widget):
        """ Mark the air and the blood """
        for label, mask in zip((1, 2), self._getMasks()):
            slicer.util.updateSegmentBinaryLabelmapFromArray(mask.astype(np.uint8), widget.outputSegmentation,
                                                             widget.editor.getSegmentID(label), widget.inputVolume)

    def _getCalibratedVolumes(self):
        return [node for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
                if node.GetAttribute(CIP_CalibrationLogic.GAIN_ATTRIBUTE) is not None]

    def _getExpectedArray(self):
        """ _getArray() calibrated to -1000 (air) and 50 (blood): the distance is 1050 HU before and after, so all the values change -50 """
        return self._getArray() - 50

    ########## Logic
    def test_calibration(self):
        """ The result is a new volume with the expected values """
        ct = self._createVolume("ct", self._getArray())
        logic = CIP_CalibrationLogic()
        calibrated = logic.calibrate(ct, self._createLabelmap(), -1000, 50)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(calibrated), self._getExpectedArray())
        self.assertEqual(slicer.util.arrayFromVolume(calibrated).dtype, np.int16)
        self.assertEqual((calibrated.GetSpacing(), calibrated.GetOrigin()), (ct.GetSpacing(), ct.GetOrigin()))
        self.assertEqual(float(calibrated.GetAttribute(logic.GAIN_ATTRIBUTE)), 1)
        self.assertEqual(float(calibrated.GetAttribute(logic.OFFSET_ATTRIBUTE)), -50)
        self.assertEqual(calibrated.GetNodeReference(logic.SOURCE_REFERENCE_ROLE), ct)
        self.assertEqual(calibrated.GetName(), "ct_calibrated")
        # The original volume was not modified
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct), self._getArray())
        self.assertIsNone(ct.GetAttribute(logic.GAIN_ATTRIBUTE))

        # Another gain: 2 * value + 850
        calibrated = logic.calibrate(ct, self._createLabelmap(), -1050, 1050)
        self.assertEqual(float(calibrated.GetAttribute(logic.GAIN_ATTRIBUTE)), 2)
        self.assertEqual(float(calibrated.GetAttribute(logic.OFFSET_ATTRIBUTE)), 850)
        self.assertEqual(slicer.util.arrayFromVolume(calibrated)[0, 0, 0], 0)
        self.assertNotEqual(calibrated.GetName(), "ct_calibrated")

    def test_truncation(self):
        """ The decimals are removed: the values are not rounded (see KNOWN ISSUE in calibrate) """
        array = self._getArray()
        array[0, 0, 0:2] = 3, -118
        # 1.2 * value + 140
        calibrated = CIP_CalibrationLogic().calibrate(self._createVolume("ct", array), self._createLabelmap(), -1000, 260)
        self.assertAlmostEqual(float(calibrated.GetAttribute(CIP_CalibrationLogic.GAIN_ATTRIBUTE)), 1.2)
        self.assertAlmostEqual(float(calibrated.GetAttribute(CIP_CalibrationLogic.OFFSET_ATTRIBUTE)), 140)
        # 143.6 and -1.6
        self.assertEqual(slicer.util.arrayFromVolume(calibrated)[0, 0, 0:2].tolist(), [143, -1])

    def test_sameName(self):
        """ The volume is not looked up by name """
        ct = self._createVolume("CT", self._getArray())
        otherArray = self._getArray(-900, 200)
        other = self._createVolume("CT", otherArray)
        calibrated = CIP_CalibrationLogic().calibrate(ct, self._createLabelmap(), -1000, 50)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(calibrated), self._getExpectedArray())
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(other), otherArray)

    def test_overflow(self):
        """ The very high values (metal) are not converted to negative values """
        array = self._getArray()
        array[0, 0, 0:2] = 32000, -32000
        calibrated = CIP_CalibrationLogic().calibrate(self._createVolume("ct", array), self._createLabelmap(), -1050, 1050)
        self.assertEqual(slicer.util.arrayFromVolume(calibrated)[0, 0, 0:2].tolist(), [32767, -32768])

    def test_wrongMarks(self):
        """ The volume cannot be calibrated if the areas are missing, equal or swapped """
        logic = CIP_CalibrationLogic()
        labelmap = self._createLabelmap()
        for airValue, bloodValue in ((40, 40), (100, -950)):
            with self.assertRaises(ValueError):
                logic.calibrate(self._createVolume("ct", self._getArray(airValue, bloodValue)), labelmap, -1000, 50)
        ct = self._createVolume("ct", self._getArray())
        with self.assertRaises(ValueError):
            logic.calibrate(ct, labelmap, 50, -1000)
        for label in (1, 2):
            labels = slicer.util.arrayFromVolume(self._createLabelmap()).copy()
            labels[labels == label] = 0
            slicer.util.updateVolumeFromArray(labelmap, labels)
            with self.assertRaises(ValueError):
                logic.calibrate(ct, labelmap, -1000, 50)
        self.assertEqual(self._getCalibratedVolumes(), [])

    def test_filteredVolume(self):
        """ The filters of other modules must use the calibrated volume, not the original of the filtered one """
        original = self._createVolume("original", self._getArray())
        filtered = self._createVolume("filtered", self._getArray())
        filtered.SetNodeReferenceID(PreProcessingLogic.ORIGINAL_CT_REFERENCE_ROLE, original.GetID())
        calibrated = CIP_CalibrationLogic().calibrate(filtered, self._createLabelmap(), -1000, 50)
        self.assertEqual(PreProcessingLogic("CIP_Calibration").getOriginalCT(calibrated), calibrated)

    ########## Panel
    def test_workflow(self):
        """ Open the module without volumes, load one, mark the areas and calibrate """
        widget = self._createWidget()
        widget.enter()
        self.assertIsNone(widget.outputSegmentation)
        self.assertFalse(widget.calibrateButton.enabled)
        self.assertFalse(widget.resetButton.enabled)

        ct = self._createVolume("ct", self._getArray())
        self.assertEqual(widget.inputVolume, ct)
        self.assertTrue(widget.calibrateButton.enabled)
        segmentation = widget.outputSegmentation.GetSegmentation()
        self.assertEqual([segmentation.GetNthSegment(i).GetName() for i in range(2)], ["Air", "Blood"])
        self.assertEqual(widget.editor.currentLabel, 1)
        widget.rbBlood.click()
        self.assertEqual(widget.editor.currentLabel, 2)
        widget.editor.selectLabel(1)
        self.assertTrue(widget.rbAir.checked)

        # Nothing was marked
        numberOfNodes = slicer.mrmlScene.GetNumberOfNodes()
        with unittest.mock.patch("slicer.util.warningDisplay") as warning:
            widget.calibrateButton.click()
            self.assertEqual(warning.call_count, 1)
            self._paint(widget)
            widget.txtAir.setText("")
            widget.calibrateButton.click()
            self.assertEqual(warning.call_count, 2)
        self.assertEqual(self._getCalibratedVolumes(), [])
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodes(), numberOfNodes)
        widget.txtAir.setText("-1000")

        # The order of the segments is not important, and the result is the same if the calibration is repeated
        segmentation.SetSegmentIndex(widget.editor.getSegmentID(2), 0)
        for i in range(2):
            widget.calibrateButton.click()
            calibrated = self._getCalibratedVolumes()
            self.assertEqual(len(calibrated), i + 1)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(calibrated[i]), self._getExpectedArray())
            self.assertEqual(widget.volumeSelector.currentNode(), ct)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct), self._getArray())

        # The marks are kept when the user goes to another module, and a volume loaded there does not change anything
        widget.exit()
        self.assertIsNone(widget.editor.widget.activeEffect())
        self._createVolume("ct2", self._getArray())
        widget.enter()
        self.assertEqual(widget.inputVolume, ct)
        self.assertEqual(slicer.util.arrayFromSegmentBinaryLabelmap(
            widget.outputSegmentation, widget.editor.getSegmentID(1), ct).sum(), self._getMasks()[0].sum())
        # They are removed by the Reset button
        widget.txtBlood.setText("60")
        widget.resetButton.click()
        self.assertEqual((widget.txtAir.text, widget.txtBlood.text), ("-1000", "50"))
        self.assertEqual(slicer.util.arrayFromVolume(widget.editor.exportLabelmap()).max(), 0)
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), 1)

        # When the volume is removed, the next one is used
        slicer.mrmlScene.RemoveNode(ct)
        slicer.app.processEvents()
        self.assertNotEqual(widget.inputVolume, ct)
        self.assertEqual(widget.inputVolume, widget.volumeSelector.currentNode())
        self.assertIsNotNone(widget.outputSegmentation)

    def test_transformedVolume(self):
        """ The marks stay in the same voxels when the volume has a transform, or it is added after marking """
        widget = self._createWidget()
        widget.enter()
        transform = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        transform.SetMatrixTransformToParent(slicer.util.vtkMatrixFromArray(
            np.array([[0, -1, 0, 500], [1, 0, 0, 20], [0, 0, 1, 7], [0, 0, 0, 1]], float)))
        ct = self._createVolume("ct", self._getArray())
        self._paint(widget)
        ct.SetAndObserveTransformNodeID(transform.GetID())
        widget.calibrateButton.click()
        ct.HardenTransform()
        widget.calibrateButton.click()
        # Start with the transform
        ct.SetAndObserveTransformNodeID(transform.GetID())
        widget.resetButton.click()
        self._paint(widget)
        widget.calibrateButton.click()
        calibrated = self._getCalibratedVolumes()
        self.assertEqual(len(calibrated), 3)
        for node in calibrated:
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(node), self._getExpectedArray())
        self.assertEqual([node.GetTransformNodeID() for node in calibrated], [transform.GetID(), None, transform.GetID()])

    def test_closeScene(self):
        """ Close the scene while the user is in the module, and in another module """
        widget = self._createWidget()
        for isActive in (True, False, True):
            widget.enter()
            ct = self._createVolume("ct", self._getArray())
            self.assertEqual(widget.inputVolume, ct)
            self._paint(widget)
            if not isActive:
                widget.exit()
            slicer.mrmlScene.Clear(0)
            slicer.app.processEvents()
            self.assertIsNone(widget.inputVolume)
            self.assertIsNone(widget.outputSegmentation)
            self.assertFalse(widget.calibrateButton.enabled)
            self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), 0)
        self._createVolume("ct", self._getArray())
        self._paint(widget)
        widget.calibrateButton.click()
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(self._getCalibratedVolumes()[0]), self._getExpectedArray())

    def test_addScene(self):
        """ Add a scene to the current one. Slicer does not crash, and the user continues with the same volume and the same marks """
        folder = tempfile.mkdtemp(prefix="CIP_CalibrationTest")
        try:
            self._createVolume("other", self._getArray(-900, 200))
            scene = os.path.join(folder, "scene.mrb")
            self.assertTrue(slicer.util.saveScene(scene))
        finally:
            slicer.mrmlScene.Clear(0)
        try:
            widget = self._createWidget()
            widget.enter()
            # The first volume of the list is not the one that is being calibrated
            self._createVolume("first", self._getArray(-900, 200))
            ct = self._createVolume("ct", self._getArray())
            widget.volumeSelector.setCurrentNode(ct)
            slicer.app.processEvents()
            self.assertEqual(widget.inputVolume, ct)
            self._paint(widget)
            widget.rbBlood.click()
            segmentation = widget.outputSegmentation
            for isActive in (True, False):
                # Also when the user is in another module
                if not isActive:
                    widget.exit()
                slicer.util.loadScene(scene)
                slicer.app.processEvents()
                if not isActive:
                    widget.enter()
                self.assertEqual((widget.volumeSelector.currentNode(), widget.inputVolume), (ct, ct))
                self.assertEqual((widget.outputSegmentation, widget.editor.segmentationNode), (segmentation, segmentation))
                self.assertEqual((widget.typeRadioButtonGroup.checkedId(), widget.editor.currentLabel), (2, 2))
                self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLSegmentationNode"), 1)
            self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLScalarVolumeNode"), 4)
            widget.calibrateButton.click()
            calibrated = self._getCalibratedVolumes()
            self.assertEqual(len(calibrated), 1)
            np.testing.assert_array_equal(slicer.util.arrayFromVolume(calibrated[0]), self._getExpectedArray())

            # The user can still change the volume
            other = slicer.util.getNode("first")
            widget.volumeSelector.setCurrentNode(other)
            slicer.app.processEvents()
            self.assertEqual(widget.inputVolume, other)
            self.assertNotEqual(widget.outputSegmentation, segmentation)
            # Load the scene in place of the current one
            slicer.util.loadScene(scene, {"clear": True})
            slicer.app.processEvents()
            self.assertEqual((widget.inputVolume.GetName(), widget.volumeSelector.nodeCount()), ("other", 1))
            self.assertEqual(widget.editor.segmentationNode, widget.outputSegmentation)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
