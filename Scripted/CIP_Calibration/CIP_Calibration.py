'''Calibrate a CT from the mean value of an area with air and an area with blood, which are marked by the user.
First version: Jorge Onieva (ACIL, jonieva@bwh.harvard.edu). 11/2014'''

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
        if volumeNode is None or volumeNode != self.inputVolume or segmentation is None or segmentation.GetScene() is None \
                or self.editor.segmentationNode != segmentation:
            self.removeOutputSegmentation()
            self.inputVolume = volumeNode
            if volumeNode is not None:
                self._createSegmentation_()
                slicer.app.applicationLogic().FitSliceToAll()

        if self.outputSegmentation is not None and slicer.app.layoutManager() is not None:
            # Set paint effect (Slicer crashes if there are no slice views)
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
        self._updateSegmentation_()

    def cleanup(self):
        """
        Called when the application closes and the module widget is destroyed.
        """
        self.removeObservers()
        self.volumeSelector.disconnect('currentNodeChanged(vtkMRMLNode*)', self._onMainVolumeChanged_)
        self.isActive = False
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
