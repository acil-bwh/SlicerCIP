from collections import OrderedDict
import os
import shutil
import vtk, qt, ctk, slicer
import numpy as np
import SimpleITK as sitk
import sitkUtils


from slicer.ScriptedLoadableModule import *
from slicer.util import VTKObservationMixin

from CIP.ui import CaseReportsWidget, CaseReportsStorageError
from CIP.logic.SlicerUtil import SlicerUtil

#
# Calc Scoring
#

# KNOWN ISSUE (see Docs/KnownIssues.md): the scores do not follow the definition of the Agatston score. The formulas are kept until
# the owner of the module decides about them. Meanwhile, this text is displayed in the panel and in the help
SCORE_NOTICE = "<b>Research use only: this is not the standard Agatston score.</b> Each lesion has a single density weight, the one " \
               "of its maximum value in the whole volume (not in each slice). The slice thickness is not taken into account. The " \
               "lesions are filtered by volume, not by area, and the voxels over the upper threshold are ignored. The mass " \
               "score is the mean HU multiplied by the volume, without calibration (it is not in mg). Do not compare these values " \
               "with the ones of other programs or with clinical risk categories."


class CIP_CalciumScoring(ScriptedLoadableModule):
    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent = parent
        self.parent.title = "Calcium Scoring"
        self.parent.contributors = ["Alex Yarmarkovich and Raul San Jose", "Applied Chest Imaging Laboratory",
                                    "Brigham and Women's Hospital"]
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.helpText = "Measure the level of calcification in the coronary arteries with a variant of the Agatston score." \
                               "<br><br>" + SCORE_NOTICE
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText

        #Add to help the reference about the method.
        #C. H McCollough, Radiology, 243(2), 2007


#
# qCIP_CalciumScoringWidget
#

class CIP_CalciumScoringWidget(ScriptedLoadableModuleWidget, VTKObservationMixin):
    # Reference from a ROI to its volume. It is saved with the scene
    ROI_VOLUME_REFERENCE_ROLE = "CIP.CalciumScoring.Volume"
    ROI_ATTRIBUTE = "CIP.CalciumScoring.ROI"
    # Center and radius that the ROI had when it was created
    ROI_DEFAULT_ATTRIBUTE = "CIP.CalciumScoring.DefaultROI"

    def __init__(self, parent=None):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        VTKObservationMixin.__init__(self)
        settings = qt.QSettings()
        self.developerMode = SlicerUtil.IsDevelopment
        if not parent:
            self.parent = slicer.qMRMLWidget()
            self.parent.setLayout(qt.QVBoxLayout())
            self.parent.setMRMLScene(slicer.mrmlScene)
        else:
            self.parent = parent
        self.layout = self.parent.layout()
        if not parent:
            self.setup()
            self.parent.show()

        self.ThresholdMin = 130.0
        self.ThresholdMax = 1000.0
        self.MinimumLesionSize = 1
        self.MaximumLesionSize = 500
        self.marchingCubes = vtk.vtkDiscreteMarchingCubes()
        self.transformPolyData = vtk.vtkTransformPolyDataFilter()

        self.volumeNode = None
        self.roiNode = None         # ROI of the current volume
        self.labelsNode = None      # Labelmap with the lesions
        self.selectedLabelList = []
        self.labelScores = []
        self.modelNodes = []
        self.numberOfLargeLesions = 0   # Regions that are not listed because of their size
        self.resultsState = None    # Data that were used to compute the lesions that are displayed (see getCurrentState)
        self.selectedRGB = [1,0,0]

        self.summary_reports=["Agatston Score","Mass Score","Volume"]

        self.labelScores = dict()
        self.totalScores=dict()
        for sr in self.summary_reports:
            self.labelScores[sr]=[]
            self.totalScores[sr]=0
              
        self.columnsDict = OrderedDict()
        self.columnsDict["CaseID"] = "CaseID"
        for sr in self.summary_reports:
            self.columnsDict[sr.replace(" ","")]=sr
        # Only the descriptions are different, so the results that were saved by previous versions are still valid
        self.columnsDict["AgatstonScore"] = "Agatston Score (non-standard variant, research only)"
        self.columnsDict["MassScore"] = "Mass Score (mean HU x mm^3, not calibrated)"

    def setup(self):
        # Instantiate and connect widgets ...
        ScriptedLoadableModuleWidget.setup(self)

        #self.logic = CIP_CalciumScoringLogic()

        #
        # Parameters Area
        #
        parametersCollapsibleButton = ctk.ctkCollapsibleButton()
        parametersCollapsibleButton.text = "Parameters"
        self.layout.addWidget(parametersCollapsibleButton)

        # Layout within the dummy collapsible button
        parametersFormLayout = qt.QFormLayout(parametersCollapsibleButton)

        self.noticeLabel = qt.QLabel(SCORE_NOTICE)
        self.noticeLabel.setWordWrap(True)
        parametersFormLayout.addRow(self.noticeLabel)

        # State of the scores. It is displayed below the table
        self.statusLabel = qt.QLabel()
        self.statusLabel.setWordWrap(True)

        #
        # target volume selector
        #
        self.inputSelector = slicer.qMRMLNodeComboBox()
        self.inputSelector.nodeTypes = ( ("vtkMRMLScalarVolumeNode"), "" )
        self.inputSelector.addEnabled = False
        self.inputSelector.removeEnabled = False
        self.inputSelector.noneEnabled = False
        self.inputSelector.showHidden = False
        self.inputSelector.showChildNodeTypes = False
        self.inputSelector.setMRMLScene( slicer.mrmlScene )
        self.inputSelector.setToolTip( "Pick the input to the algorithm." )
        parametersFormLayout.addRow("Target Volume: ", self.inputSelector)
        self.inputSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onVolumeChanged)
        self.volumeNode = self.inputSelector.currentNode()
        
        self.ThresholdRange = ctk.ctkRangeWidget()
        self.ThresholdRange.minimum = 0
        self.ThresholdRange.maximum = 2000
        self.ThresholdRange.setMinimumValue(self.ThresholdMin)
        self.ThresholdRange.setMaximumValue(self.ThresholdMax)
        self.ThresholdRange.connect("minimumValueChanged(double)", self.onThresholdMinChanged)
        self.ThresholdRange.connect("maximumValueChanged(double)", self.onThresholdMaxChanged)
        parametersFormLayout.addRow("Threshold Value", self.ThresholdRange)
        self.ThresholdRange.setMinimumValue(self.ThresholdMin)
        self.ThresholdRange.setMaximumValue(self.ThresholdMax)

        self.LesionSizeRange= ctk.ctkRangeWidget()
        self.LesionSizeRange.minimum = 0.5
        self.LesionSizeRange.maximum = 1000
        self.LesionSizeRange.setMinimumValue(self.MinimumLesionSize)
        self.LesionSizeRange.setMaximumValue(self.MaximumLesionSize)
        self.LesionSizeRange.connect("minimumValueChanged(double)", self.onMinSizeChanged)
        self.LesionSizeRange.connect("maximumValueChanged(double)", self.onMaxSizeChanged)
        parametersFormLayout.addRow("Lesion Size (mm^3)", self.LesionSizeRange)
        self.LesionSizeRange.setMinimumValue(self.MinimumLesionSize)
        self.LesionSizeRange.setMaximumValue(self.MaximumLesionSize)

        self.scoreField=dict()
        for sr in self.summary_reports:
          self.scoreField[sr] = qt.QLineEdit()
          self.scoreField[sr].setText("0")
          # The values that are saved are always the computed ones
          self.scoreField[sr].setReadOnly(True)
          parametersFormLayout.addRow("Total "+sr, self.scoreField[sr])
        
        
        #
        # Update button and Select Table
        #
        
        self.updateButton = qt.QPushButton("Update")
        self.updateButton.toolTip = "Update calcium score computation"
        self.updateButton.enabled = True
        self.updateButton.setFixedSize(100, 50)
        #parametersFormLayout.addRow("", self.updateButton)
        
        self.updateButton.connect('clicked()', self.onUpdate)
        
        #
        # Select table
        #
        self.selectLabels = qt.QTableWidget()
        #self.selectLabels.horizontalHeader().hide()
        self.selectLabels.verticalHeader().hide()
        self.selectLabels.setColumnCount(6)
        self.selectLabels.itemChanged.connect(self.onItemChanged)
        
        #Add row with columns name
        col_names=["","Agatston Score","Mass Score","Volume (mm^3)","Mean HU","Max HU"]
        self.selectLabels.setHorizontalHeaderLabels(col_names)
        
        parametersFormLayout.addRow(self.updateButton, self.selectLabels)

        parametersFormLayout.addRow(self.statusLabel)

        #
        # Save Widget Area
        #

        #self.saveCollapsibleButton = ctk.ctkCollapsibleButton()
        #self.saveCollapsibleButton.text = "Saving"
        #self.layout.addWidget(self.saveCollapsibleButton)

        self.reportsWidget = CaseReportsWidget(self.moduleName, self.columnsDict, parentWidget=self.parent)
        self.reportsWidget.setup()
        self.reportsWidget.showPrintButton(False)
        
        self.reportsWidget.addObservable(self.reportsWidget.EVENT_SAVE_BUTTON_CLICKED, self.onSaveReport)

        #
        # ROI Area
        #
        self.roiCollapsibleButton = ctk.ctkCollapsibleButton()
        self.roiCollapsibleButton.text = "ROI"
        self.roiCollapsibleButton.setChecked(False)
        self.layout.addWidget(self.roiCollapsibleButton)

        # Layout within the dummy collapsible button
        roiFormLayout = qt.QFormLayout(self.roiCollapsibleButton)

        #
        # ROI
        #
        self.ROIWidget = slicer.qMRMLMarkupsROIWidget()
        self.ROIWidget.setMRMLScene(slicer.mrmlScene)
        roiFormLayout.addRow("", self.ROIWidget)

        # Add vertical spacer
        self.layout.addStretch(1)

        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.StartCloseEvent, self.onSceneStartClose)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndCloseEvent, self.onSceneChanged)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndImportEvent, self.onSceneChanged)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.NodeRemovedEvent, self.removeUnusedROIs)

        self.onVolumeChanged(self.inputSelector.currentNode())

    def enter(self):
        self.updateROI()
        self.updateStatus()

    def exit(self):
        if self.roiNode is not None:
            self.roiNode.SetDisplayVisibility(False)

    def cleanup(self):
        self.inputSelector.disconnect("currentNodeChanged(vtkMRMLNode*)", self.onVolumeChanged)
        self.removeObservers()
        self.clearResults()
        self.ROIWidget.setMRMLMarkupsNode(None)
        if self.roiNode is not None:
            # The ROI is not removed. It will be used again if the module is reloaded
            self.roiNode.SetDisplayVisibility(False)
            self.roiNode = None
        if self.reportsWidget is not None:
            self.reportsWidget.cleanup()
            self.reportsWidget = None

    def onSceneStartClose(self, caller, event):
        """ All the nodes are going to be removed """
        self.clearResults()
        self.setROINode(None)

    def onSceneChanged(self, caller, event):
        """ A scene was closed or loaded """
        self.onVolumeChanged(self.inputSelector.currentNode())

    def addLabel(self, row, rgb, values):
        # These changes are not made by the user
        wasBlocked = self.selectLabels.blockSignals(True)
        self.selectLabels.setRowCount(row+1)

        item0 = qt.QTableWidgetItem('')
        item0.setFlags(qt.Qt.ItemIsUserCheckable | qt.Qt.ItemIsEnabled)
        item0.setCheckState(qt.Qt.Unchecked)
        self.selectLabels.setItem(row,0,item0)

        for ii,val in enumerate(values):
          item1 = qt.QTableWidgetItem('')
          color=qt.QColor()
          color.setRgbF(rgb[0],rgb[1],rgb[2])
          item1.setData(qt.Qt.BackgroundRole,color)
          # The color of the text of the theme of Slicer could be too similar to the color of the lesion
          isLight = 0.299*rgb[0] + 0.587*rgb[1] + 0.114*rgb[2] > 0.5
          item1.setData(qt.Qt.ForegroundRole, qt.QColor(0,0,0) if isLight else qt.QColor(255,255,255))
          item1.setText("%.02f"%val)
          self.selectLabels.setItem(row,1+ii,item1)
        self.selectLabels.blockSignals(wasBlocked)

    def onItemChanged(self, item):
        """ The user has checked or unchecked a lesion (with the mouse or the keyboard) """
        if item.column() != 0:
            # The cells with the values do not have a check box
            return
        if item.checkState() == qt.Qt.Checked:
            self.selectedLabelList[item.row()] = 1
        else:
            self.selectedLabelList[item.row()] = 0
        #print "LIST=", self.selectedLabelList
        self.computeTotalScore()
        self.updateModels()

    def computeTotalScore(self):
        for sr in self.summary_reports:
            self.totalScores[sr] = 0
        
        for n in range(0, len(self.selectedLabelList)):
            if self.selectedLabelList[n] == 1:
                for sr in self.summary_reports:
                    self.totalScores[sr] = self.totalScores[sr] + self.labelScores[sr][n]

        for sr in self.summary_reports:
            self.scoreField[sr].setText(str(self.totalScores[sr]))

    def updateModels(self):
        for n in range(0, len(self.selectedLabelList)):
            model = self.modelNodes[n]
            dnode = model.GetDisplayNode()
            if dnode is None:
                # The user removed the model
                continue
            rgb = [1,0,0]
            if self.selectedLabelList[n] == 1:
                rgb = self.selectedRGB
            else:
                ct=slicer.mrmlScene.GetNodeByID('vtkMRMLColorTableNodeLabels')
                ct.GetLookupTable().GetColor(n+1,rgb)

            dnode.SetColor(rgb)


    def onVolumeChanged(self, value):
        if value is None or value != self.volumeNode:
            # The lesions that are displayed belong to the previous volume
            self.clearResults()
        self.removeObservers(self.onVolumeModified)
        self.volumeNode = value
        if self.volumeNode is not None:
            self.addObserver(self.volumeNode, self.volumeNode.ImageDataModifiedEvent, self.onVolumeModified)
            self.addObserver(self.volumeNode, vtk.vtkCommand.ModifiedEvent, self.onVolumeModified)
            self.addObserver(self.volumeNode, self.volumeNode.TransformModifiedEvent, self.onVolumeModified)
        self.updateROI()
        self.updateStatus()

    def onVolumeModified(self, caller, event):
        if self.roiNode is None:
            # The volume was empty when it was selected
            self.updateROI()
        elif self.resultsState is None:
            self.centerROI(self.roiNode)
        self.updateStatus()

    def hasVoxels(self):
        return self.volumeNode is not None and self.volumeNode.GetImageData() is not None \
            and min(self.volumeNode.GetImageData().GetDimensions()) > 0

    def updateROI(self):
        """ Display the ROI of the current volume. The first time, create it in the center of the volume """
        if slicer.mrmlScene.IsClosing() or slicer.mrmlScene.IsImporting():
            # It will be done at the end (see onSceneChanged)
            return
        currentROI = None
        for node in slicer.util.getNodesByClass("vtkMRMLMarkupsROINode"):
            if not node.GetAttribute(self.ROI_ATTRIBUTE):
                continue
            if self.volumeNode is not None and node.GetNodeReferenceID(self.ROI_VOLUME_REFERENCE_ROLE) == self.volumeNode.GetID():
                currentROI = node

        if currentROI is None and self.hasVoxels():
            currentROI = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsROINode", "Calcium ROI")
            currentROI.SetAttribute(self.ROI_ATTRIBUTE, "1")
            currentROI.SetNodeReferenceID(self.ROI_VOLUME_REFERENCE_ROLE, self.volumeNode.GetID())
            # Do not cover the lesions
            currentROI.CreateDefaultDisplayNodes()
            currentROI.GetDisplayNode().SetFillVisibility(False)
        self.centerROI(currentROI)
        self.setROINode(currentROI)

    def centerROI(self, roiNode):
        """ Place a ROI in the center of the current volume, unless the user has modified it. The geometry of the volume could have
        been set after creating the ROI
        :param roiNode: vtkMRMLMarkupsROINode or None
        """
        if roiNode is None or not self.hasVoxels():
            return
        lastDefault = roiNode.GetAttribute(self.ROI_DEFAULT_ATTRIBUTE)
        if lastDefault is not None:
            current = list(roiNode.GetCenter()) + [x / 2.0 for x in roiNode.GetSize()]
            if roiNode.GetParentTransformNode() is not None or \
                    any(abs(float(x) - y) > 0.001 for x, y in zip(lastDefault.split(), current)):
                return
        elif roiNode.GetNumberOfControlPoints() > 0:
            # It is not known if it was modified
            return
        xyz = [0,0,0]
        c=[0,0,0]
        slicer.vtkMRMLSliceLogic.GetVolumeRASBox(self.volumeNode,xyz,c)
        xyz[:]=[x*0.2 for x in xyz]
        default = " ".join(repr(float(x)) for x in c + xyz)
        if default != lastDefault:
            roiNode.SetAttribute(self.ROI_DEFAULT_ATTRIBUTE, default)
            roiNode.SetXYZ(c)
            roiNode.SetRadiusXYZ(xyz)

    def removeUnusedROIs(self, caller=None, event=None):
        """ Remove the ROIs of the volumes that were removed from the scene """
        if slicer.mrmlScene.IsClosing() or slicer.mrmlScene.IsImporting():
            return
        for node in slicer.util.getNodesByClass("vtkMRMLMarkupsROINode"):
            if node.GetAttribute(self.ROI_ATTRIBUTE) and node.GetNodeReference(self.ROI_VOLUME_REFERENCE_ROLE) is None:
                if node is self.roiNode:
                    self.setROINode(None)
                slicer.mrmlScene.RemoveNode(node)

    def setROINode(self, roiNode):
        """ Show a ROI and hide the previous one
        :param roiNode: vtkMRMLMarkupsROINode or None
        """
        self.removeObservers(self.updateStatus)
        if self.roiNode is not None and self.roiNode != roiNode:
            self.roiNode.SetDisplayVisibility(False)
        self.roiNode = roiNode
        self.ROIWidget.setMRMLMarkupsNode(roiNode)
        if roiNode is not None:
            roiNode.SetDisplayVisibility(True)
            for event in (vtk.vtkCommand.ModifiedEvent, roiNode.PointModifiedEvent, roiNode.TransformModifiedEvent):
                self.addObserver(roiNode, event, self.updateStatus)

    def onMinSizeChanged(self, value):
        self.MinimumLesionSize = value
        self.updateStatus()

    def onMaxSizeChanged(self, value):
        self.MaximumLesionSize = value
        self.updateStatus()

    def onThresholdMinChanged(self, value):
        self.ThresholdMin = value
        self.updateStatus()

    def onThresholdMaxChanged(self, value):
        self.ThresholdMax = value
        self.updateStatus()

    def onUpdate(self):
        self.createModels()

    def getCurrentState(self):
        """ Get everything that the list of lesions depends on: the voxels and the geometry of the volume, the voxels that are
        inside of the ROI, and the limits of the panel
        :return: tuple, or None if there is not a volume
        """
        if self.volumeNode is None or self.volumeNode.GetImageData() is None or self.roiNode is None:
            return None
        ijkToRAS = vtk.vtkMatrix4x4()
        self.volumeNode.GetIJKToRASMatrix(ijkToRAS)
        return self.volumeNode.GetID(), self.volumeNode.GetImageData().GetMTime(), \
            tuple(ijkToRAS.GetElement(i, j) for i in range(4) for j in range(4)), self.getROIExtent(), \
            self.ThresholdMin, self.ThresholdMax, self.MinimumLesionSize, self.MaximumLesionSize

    def getROIExtent(self):
        """ Get the indexes of the voxels that are inside of the ROI
        :return: tuple (minI, maxI, minJ, maxJ, minK, maxK), or None if the ROI does not contain any voxel or there is a non-linear
            transform
        """
        if self.getNodeWithNonLinearTransform() is not None:
            return None
        extent = [0, -1, 0, -1, 0, -1]
        if not slicer.vtkSlicerCropVolumeLogic.GetVoxelBasedCropOutputExtent(self.roiNode, self.volumeNode, extent, True) \
                or any(extent[2 * i] > extent[2 * i + 1] for i in range(3)):
            return None
        return tuple(extent)

    def getNodeWithNonLinearTransform(self):
        """ The volume cannot be cropped with a non-linear transform. Slicer adds one to the CTs with variable slice spacing
        :return: the volume, the ROI, or None if both of them can be used
        """
        for node in (self.volumeNode, self.roiNode):
            if node is not None and node.GetParentTransformNode() is not None \
                    and not node.GetParentTransformNode().IsTransformToWorldLinear():
                return node
        return None

    def clearResults(self):
        """ Remove the lesions and the scores that are displayed """
        self.resultsState = None
        self.deleteModels()
        if self.labelsNode is not None:
            slicer.mrmlScene.RemoveNode(self.labelsNode)
            self.labelsNode = None
        self.selectLabels.setRowCount(0)
        self.selectedLabelList = []
        for sr in self.summary_reports:
            self.labelScores[sr] = []
        self.computeTotalScore()
        self.updateStatus()

    def updateStatus(self, caller=None, event=None):
        """ Tell the user if the scores that are displayed are the ones of the current data """
        if self.resultsState is None:
            text = "Press Update to search the lesions inside of the ROI."
        elif self.resultsState != self.getCurrentState():
            text = "The volume, the ROI or the limits have changed. Press Update to compute the lesions again. " \
                   "The scores cannot be saved until then."
        else:
            text = "{} lesions found. Check the ones that have to be included in the total.".format(len(self.selectedLabelList))
            if self.numberOfLargeLesions > 0:
                text += " {} regions larger than {:g} mm^3 are not listed.".format(self.numberOfLargeLesions, self.MaximumLesionSize)
        self.statusLabel.setText(text)

    def deleteModels(self):
        for m in self.modelNodes:
            if m.GetScene() is None:
                # The user removed it
                continue
            m.SetAndObservePolyData(None)
            dnode = m.GetDisplayNode()
            if dnode is not None:
                # It has to be the first one, because it is removed from the scene with its model
                slicer.mrmlScene.RemoveNode(dnode)
            slicer.mrmlScene.RemoveNode(m)
        self.modelNodes = []

    def onSaveReport(self):
        """ Save the current values in a persistent csv file
        """
        self.statsAsCSV(self.reportsWidget, self.volumeNode)

    def statsAsCSV(self, repWidget, volumeNode):
        if self.resultsState is None:
            slicer.util.warningDisplay("No statistics calculated. Please press Update first.", windowTitle="Data not existing")
            return
        if self.resultsState != self.getCurrentState():
            # The volume, the ROI or the limits of the panel are not the ones that were used
            self.updateStatus()
            slicer.util.warningDisplay("The volume, the ROI or the limits have changed after the scores were computed. "
                                       "The data were not saved. Please press Update again.", windowTitle="Data out of date")
            return
        row={}
        row['CaseID']=volumeNode.GetName()
        for sr in self.summary_reports:
            row[sr.replace(" ","")]=self.totalScores[sr]

        try:
            repWidget.insertRow(**row)
        except CaseReportsStorageError as ex:
            slicer.util.errorDisplay("The data were not saved: {}".format(ex), windowTitle="Save results")
            return
        slicer.util.infoDisplay("The data were saved successfully", windowTitle="Data saved")


    def computeDensityScore(self, d):
        # KNOWN ISSUE (see Docs/KnownIssues.md): the result is 2 for the values under 129, if the lower threshold allows them
        score = 0
        if d > 129 and d < 200:
            score = 1
        elif d < 300:
            score = 2
        elif d < 400:
            score = 3
        else:
            score = 4
        return score

    def createModels(self):
        self.clearResults()
        self.centerROI(self.roiNode)
        if self.volumeNode and self.volumeNode.GetImageData() and self.roiNode:
            node = self.getNodeWithNonLinearTransform()
            if node is not None:
                slicer.util.warningDisplay("\"{}\" has a non-linear transform (\"{}\"). Please harden it first (Transforms module). "
                                           "Slicer adds this kind of transform to the CTs with variable slice spacing.".format(
                                               node.GetName(), node.GetParentTransformNode().GetName()), windowTitle="Calcium Scoring")
                return
            if self.getROIExtent() is None:
                slicer.util.warningDisplay("The ROI does not contain any voxel of the volume.", windowTitle="Calcium Scoring")
                return
            croppedNode = slicer.vtkMRMLScalarVolumeNode()
            croppedNode.SetHideFromEditors(1)
            slicer.mrmlScene.AddNode(croppedNode)
            try:
                slicer.vtkSlicerCropVolumeLogic().CropVoxelBased(self.roiNode, self.volumeNode, croppedNode)
                croppedImage    = sitkUtils.PullVolumeFromSlicer(croppedNode)
            finally:
                slicer.mrmlScene.RemoveNode(croppedNode)
            thresholdImage  = sitk.BinaryThreshold(croppedImage,self.ThresholdMin, self.ThresholdMax, 1, 0)
            connectedCompImage  =sitk.ConnectedComponent(thresholdImage, True)
            relabelImage  =sitk.RelabelComponent(connectedCompImage)
            labelStatFilter =sitk.LabelStatisticsImageFilter()
            labelStatFilter.Execute(croppedImage, relabelImage)
            if relabelImage.GetPixelID() != sitk.sitkInt16:
                relabelImage = sitk.Cast( relabelImage, sitk.sitkInt16 )
            self.labelsNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", "Calcium lesions")
            sitkUtils.PushVolumeToSlicer(relabelImage, targetNode=self.labelsNode)
            self.labelsNode.SetAndObserveTransformNodeID(self.volumeNode.GetTransformNodeID())
            # The list of lesions is not saved with the scene, and the module would not recognize its labelmap and its models
            self.labelsNode.SetSaveWithScene(False)
            if self.labelsNode.GetDisplayNode() is not None:
                self.labelsNode.GetDisplayNode().SetSaveWithScene(False)

            count = 0
            self.numberOfLargeLesions = 0
            # The spacing of the volume could have changed since it was selected
            sx, sy, sz = self.volumeNode.GetSpacing()
            #Computation of the score follows this paper:
            #C. H McCollough, Radiology, 243(2), 2007
            
            # The lesions are sorted by size. The label 0 is the background, not a lesion
            for n in sorted(label for label in labelStatFilter.GetLabels() if label != 0):
                max = labelStatFilter.GetMaximum(n)
                mean = labelStatFilter.GetMean(n)
                size = labelStatFilter.GetCount(n)
                volume = size*(sx*sy*sz)
                if volume > self.MaximumLesionSize:
                    self.numberOfLargeLesions += 1
                    continue

                if volume < self.MinimumLesionSize:
                    break
                
                density_score = self.computeDensityScore(max)

                # KNOWN ISSUE (see Docs/KnownIssues.md): it is not the standard score. The weight depends on the maximum of the whole
                # lesion and not of each slice, it is not corrected by the slice thickness, the minimum size is a volume, and
                # the voxels over the upper threshold and the lesions over the maximum size are ignored
                #Agatston score is \sum_i area_i * density_score_i
                #For now we assume that all the plaques have the same density score
                score = size*(sx*sy)*density_score
                
                # KNOWN ISSUE (see Docs/KnownIssues.md): HU * mm^3, without the calibration factor of the reference
                mass_score = mean*volume

                #print "label = ", n, "  max = ", max, " score = ", score, " voxels = ", size
                self.labelScores["Agatston Score"].append(score)
                self.labelScores["Mass Score"].append(mass_score)
                self.labelScores["Volume"].append(volume)
                self.selectedLabelList.append(0)
                self.marchingCubes.SetInputData(self.labelsNode.GetImageData())
                self.marchingCubes.SetValue(0, n)
                self.marchingCubes.Update()
                    
                self.transformPolyData.SetInputData(self.marchingCubes.GetOutput())
                mat = vtk.vtkMatrix4x4()
                self.labelsNode.GetIJKToRASMatrix(mat)
                trans = vtk.vtkTransform()
                trans.SetMatrix(mat)
                self.transformPolyData.SetTransform(trans)
                self.transformPolyData.Update()
                poly = vtk.vtkPolyData()
                poly.DeepCopy(self.transformPolyData.GetOutput())
                    
                modelNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLModelNode", "Calcium lesion {}".format(count + 1))
                modelNode.SetAndObserveTransformNodeID(self.volumeNode.GetTransformNodeID())
                modelNode.SetSaveWithScene(False)
                dnode = slicer.vtkMRMLModelDisplayNode()
                dnode.SetSaveWithScene(False)
                slicer.mrmlScene.AddNode(dnode)
                modelNode.AddAndObserveDisplayNodeID(dnode.GetID())
                modelNode.SetAndObservePolyData(poly)

                ct=slicer.mrmlScene.GetNodeByID('vtkMRMLColorTableNodeLabels')
                rgb = [0,0,0]
                ct.GetLookupTable().GetColor(count+1,rgb)
                dnode.SetColor(rgb)
                #Enable Slice intersection
                dnode.SetSliceDisplayMode(0)
                dnode.SetVisibility2D(True)

                self.addLabel(count, rgb, [score,mass_score,volume,mean,max])
                count = count+1

                self.modelNodes.append(modelNode)
            self.resultsState = self.getCurrentState()
            self.updateStatus()


class CIP_CalciumScoringTest(ScriptedLoadableModuleTest):
    """ Tests with synthetic volumes. The expected values were computed by hand with the formulas of this module, which are NOT the
    standard ones (see SCORE_NOTICE) """
    SPACING = (0.5, 0.5, 3.0)       # A voxel has 0.25 mm^2 and 0.75 mm^3

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.widget = slicer.modules.cip_calciumscoring.createNewWidgetRepresentation().self()

    def tearDown(self):
        self.widget.cleanup()
        slicer.mrmlScene.Clear(0)

    ########## Tools
    def createVolume(self, name, lesions=(), spacing=SPACING):
        """ Create a volume of 100x100x40 voxels with a value of 40 HU
        :param lesions: list of (slice k, slice j, slice i, HU)
        """
        array = np.full((40, 100, 100), 40, np.int16)
        for k, j, i, value in lesions:
            array[k, j, i] = value
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", name)
        node.SetSpacing(spacing)
        slicer.util.updateVolumeFromArray(node, array)
        node.CreateDefaultDisplayNodes()
        return node

    def createVolumeWith4Lesions(self, name):
        return self.createVolume(name, [
            (slice(18, 19), slice(42, 46), slice(42, 46), 180),     # 16 voxels, weight 1
            (slice(20, 22), slice(50, 55), slice(50, 55), 350),     # 50 voxels, weight 3
            (slice(24, 25), slice(45, 48), slice(55, 58), 950),     # 9 voxels, weight 4
            (slice(26, 27), slice(42, 44), slice(42, 44), 250),     # 8 voxels, weight 2: two squares that share only a corner
            (slice(26, 27), slice(44, 46), slice(44, 46), 250)])

    def update(self, volume, radius=(12, 12, 54)):
        """ Select a volume, place the ROI in the center and press the button """
        self.widget.inputSelector.setCurrentNode(volume)
        self.widget.roiNode.SetRadiusXYZ(radius)
        self.widget.updateButton.click()

    def getRows(self):
        table = self.widget.selectLabels
        return [[float(table.item(row, column).text()) for column in range(1, 6)] for row in range(table.rowCount)]

    def getTotals(self):
        return [float(self.widget.scoreField[name].text) for name in ("Agatston Score", "Mass Score", "Volume")]

    def check(self, row, checked=True):
        self.widget.selectLabels.item(row, 0).setCheckState(qt.Qt.Checked if checked else qt.Qt.Unchecked)

    def getSavedRows(self):
        logic = self.widget.reportsWidget.logic
        logic.refresh()
        return logic.tableNode.GetNumberOfRows()

    ########## Tests
    def test_scores(self):
        """ Values of each lesion, total of the ones that are checked, and saved results """
        self.update(self.createVolumeWith4Lesions("case1"))
        # Agatston (area * weight), mass (mean * volume), volume, mean, maximum. Sorted by size
        self.assertEqual(self.getRows(), [[37.5, 13125, 37.5, 350, 350],
                                          [4, 2160, 12, 180, 180],
                                          [9, 6412.5, 6.75, 950, 950],
                                          [4, 1500, 6, 250, 250]])
        self.assertEqual(self.getTotals(), [0, 0, 0])
        self.assertEqual(len(self.widget.modelNodes), 4)
        # The model of each row is around its lesion
        for modelNode, expectedBounds in zip(self.widget.modelNodes, ((24.75, 27.25, 24.75, 27.25, 58.5, 64.5),
                                                                      (20.75, 22.75, 20.75, 22.75, 52.5, 55.5),
                                                                      (27.25, 28.75, 22.25, 23.75, 70.5, 73.5),
                                                                      (20.75, 22.75, 20.75, 22.75, 76.5, 79.5))):
            bounds = [0] * 6
            modelNode.GetRASBounds(bounds)
            for value, expected in zip(bounds, expectedBounds):
                self.assertAlmostEqual(value, expected, delta=0.01)

        self.check(0)
        self.check(2)
        self.assertEqual(self.getTotals(), [46.5, 19537.5, 44.25])
        self.assertEqual(self.widget.modelNodes[0].GetDisplayNode().GetColor(), (1, 0, 0))
        # A click in a cell without a check box does not modify the selection
        self.widget.selectLabels.itemClicked(self.widget.selectLabels.item(0, 1))
        self.assertEqual(self.getTotals(), [46.5, 19537.5, 44.25])
        self.check(1)
        self.check(3)
        self.assertEqual(self.getTotals(), [54.5, 23197.5, 62.25])
        self.check(3, False)
        self.assertEqual(self.getTotals(), [50.5, 21697.5, 56.25])

        saved = self.getSavedRows()
        self.widget.reportsWidget.saveButton.click()
        self.assertEqual(self.getSavedRows(), saved + 1)
        row = self.widget.reportsWidget.logic.getLastRow()
        self.assertEqual(row["CaseID"], "case1")
        self.assertEqual([float(row[key]) for key in ("AgatstonScore", "MassScore", "Volume")], [50.5, 21697.5, 56.25])

    def test_backgroundIsNotALesion(self):
        """ The tissue around a lesion is not listed, even if the ROI is so small that its size is the one of a lesion """
        volume = self.createVolume("small", [(slice(20, 21), slice(45, 48), slice(45, 48), 250)])
        self.widget.inputSelector.setCurrentNode(volume)
        # The center of the lesion is the voxel (46, 46, 20)
        self.widget.roiNode.SetXYZ(23, 23, 60)
        self.update(volume, (3, 3, 4.5))
        self.assertEqual(self.getRows(), [[4.5, 1687.5, 6.75, 250, 250]])
        # Without any lesion
        self.widget.ThresholdRange.setMinimumValue(300)
        self.widget.updateButton.click()
        self.assertEqual(self.getRows(), [])
        self.assertEqual(self.getTotals(), [0, 0, 0])

    def test_lesionSize(self):
        """ The regions outside of the size limits are not listed, and the user knows it """
        self.update(self.createVolume("sizes", [
            (slice(15, 25), slice(40, 60), slice(40, 60), 500),     # 3000 mm^3
            (slice(30, 31), slice(45, 48), slice(45, 48), 250),
            (slice(33, 34), slice(45, 46), slice(45, 46), 250)]))    # 0.75 mm^3
        self.assertEqual(self.getRows(), [[4.5, 1687.5, 6.75, 250, 250]])
        self.assertIn("1 regions larger than 500 mm^3", self.widget.statusLabel.text)

    def test_volumeChange(self):
        """ The scores of a volume are never displayed or saved as the scores of another one """
        volume1 = self.createVolumeWith4Lesions("patient1")
        volume2 = self.createVolume("patient2", [(slice(20, 21), slice(45, 48), slice(45, 48), 250)])
        self.update(volume1)
        self.check(0)
        saved = self.getSavedRows()
        self.widget.inputSelector.setCurrentNode(volume2)
        self.assertEqual(self.getTotals(), [0, 0, 0])
        self.assertEqual(self.getRows(), [])
        self.assertEqual(self.widget.modelNodes, [])
        self.widget.reportsWidget.saveButton.click()
        self.assertEqual(self.getSavedRows(), saved)

        self.update(volume2)
        self.assertEqual(self.getRows(), [[4.5, 1687.5, 6.75, 250, 250]])
        self.check(0)
        self.widget.reportsWidget.saveButton.click()
        self.assertEqual(self.getSavedRows(), saved + 1)
        row = self.widget.reportsWidget.logic.getLastRow()
        self.assertEqual((row["CaseID"], float(row["AgatstonScore"])), ("patient2", 4.5))

        # A volume without calcium after one with calcium
        self.update(self.createVolume("patient3"))
        self.assertEqual((self.getRows(), self.getTotals()), ([], [0, 0, 0]))
        slicer.mrmlScene.RemoveNode(self.widget.volumeNode)
        slicer.app.processEvents()
        self.assertEqual((self.getRows(), self.getTotals()), ([], [0, 0, 0]))

    def test_dataModified(self):
        """ The scores cannot be saved if the data are not the ones that were used to compute them """
        volume = self.createVolume("modified", [(slice(20, 21), slice(45, 48), slice(45, 48), 250)])
        saved = self.getSavedRows()

        def modifySpacing():
            volume.SetSpacing(1, 1, 3)
            self.widget.roiNode.SetXYZ(50, 50, 60)

        def modifyVoxels():
            slicer.util.arrayFromVolume(volume)[20, 45, 45] = 420
            slicer.util.arrayFromVolumeModified(volume)

        # Lesion of 9 voxels with a volume of 6.75 mm^3 (or 27, when the spacing is changed)
        for modify, expected in (
                (lambda: self.widget.ThresholdRange.setMinimumValue(200), [4.5, 1687.5, 6.75, 250, 250]),
                (lambda: self.widget.roiNode.SetRadiusXYZ(10, 10, 54), [4.5, 1687.5, 6.75, 250, 250]),
                (modifySpacing, [18, 6750, 27, 250, 250]),
                # Mean: (8 * 250 + 420) / 9
                (modifyVoxels, [36, 7260, 27, 268.89, 420])):
            self.update(volume)
            self.check(0)
            modify()
            self.assertIn("have changed", self.widget.statusLabel.text)
            self.widget.reportsWidget.saveButton.click()
            self.assertEqual(self.getSavedRows(), saved)
            self.widget.updateButton.click()
            self.assertEqual(self.getRows(), [expected])
            self.assertEqual(self.getTotals(), [0, 0, 0])

    def test_roi(self):
        """ There is a ROI for each volume, it is saved in the scene, and it is hidden when the user leaves the module """
        volume1 = self.createVolume("roi1", [(slice(20, 21), slice(45, 48), slice(45, 48), 250)])
        volume2 = self.createVolume("roi2")
        self.widget.inputSelector.setCurrentNode(volume1)
        roi1 = self.widget.roiNode
        # 20% of the size of the volume, in the center
        self.assertEqual([round(x, 3) for x in roi1.GetSize()], [20, 20, 48])
        self.assertEqual([round(x, 3) for x in roi1.GetCenter()], [24.75, 24.75, 58.5])
        roi1.SetXYZ(10, 10, 10)
        self.widget.updateButton.click()
        self.assertEqual(self.getRows(), [])
        self.widget.inputSelector.setCurrentNode(volume2)
        self.assertIsNot(self.widget.roiNode, roi1)
        self.assertFalse(roi1.GetDisplayVisibility())
        self.assertTrue(self.widget.roiNode.GetDisplayVisibility())
        self.widget.exit()
        self.assertFalse(self.widget.roiNode.GetDisplayVisibility())
        self.widget.enter()
        self.assertTrue(self.widget.roiNode.GetDisplayVisibility())

        # A ROI outside of the volume
        self.widget.roiNode.SetXYZ(1000, 0, 0)
        self.widget.updateButton.click()
        self.assertEqual(self.getRows(), [])
        self.assertIsNone(self.widget.resultsState)

        # The ROI of a volume that is removed is also removed
        slicer.mrmlScene.RemoveNode(volume2)
        slicer.app.processEvents()
        self.assertIs(self.widget.volumeNode, volume1)
        self.assertIs(self.widget.roiNode, roi1)
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLMarkupsROINode"), 1)

        # Load the scene again
        slicer.mrmlScene.SetSaveToXMLString(1)
        slicer.mrmlScene.Commit()
        xml = slicer.mrmlScene.GetSceneXMLString()
        slicer.mrmlScene.Clear(0)
        slicer.mrmlScene.SetLoadFromXMLString(1)
        slicer.mrmlScene.SetSceneXMLString(xml)
        try:
            slicer.mrmlScene.Import()
        finally:
            slicer.mrmlScene.SetLoadFromXMLString(0)
            slicer.mrmlScene.SetSaveToXMLString(0)
        slicer.app.processEvents()
        self.assertEqual(self.widget.volumeNode.GetName(), "roi1")
        self.assertEqual(slicer.mrmlScene.GetNumberOfNodesByClass("vtkMRMLMarkupsROINode"), 1)
        self.assertEqual(self.widget.roiNode.GetNodeReferenceID(self.widget.ROI_VOLUME_REFERENCE_ROLE), self.widget.volumeNode.GetID())

    def test_defaultROI(self):
        """ The ROI is in the center of the volume, also if its geometry is set after selecting it. The ROI of the user is not moved """
        def getROI():
            return [round(x, 3) for x in list(self.widget.roiNode.GetCenter()) + list(self.widget.roiNode.GetSize())]
        volume = self.createVolumeWith4Lesions("late")
        volume.SetSpacing(1, 1, 1)
        self.widget.inputSelector.setCurrentNode(volume)
        self.assertEqual(getROI(), [49.5, 49.5, 19.5, 40, 40, 16])
        volume.SetSpacing(self.SPACING)
        self.assertEqual(getROI(), [24.75, 24.75, 58.5, 20, 20, 48])
        self.widget.updateButton.click()
        rows = self.getRows()
        self.assertEqual(len(rows), 4)
        # It is not moved while there are lesions displayed, but they are not valid until the user presses the button
        volume.SetOrigin(100, 0, 0)
        self.assertEqual(getROI()[0], 24.75)
        self.assertIn("have changed", self.widget.statusLabel.text)
        self.widget.updateButton.click()
        self.assertEqual((getROI()[0], self.getRows()), (124.75, rows))

        # The user moves the ROI
        self.widget.roiNode.SetXYZ(120, 24, 58)
        for origin in ((0, 0, 0), (100, 0, 0)):
            volume.SetOrigin(origin)
            self.widget.updateButton.click()
            self.assertEqual(getROI(), [120, 24, 58, 20, 20, 48])

    def test_savedScene(self):
        """ The lesions are temporary: they would be displayed next to the new ones, and they would not be in the list """
        self.update(self.createVolumeWith4Lesions("saved"))
        folder = slicer.util.tempDirectory()
        try:
            path = os.path.join(folder, "scene.mrb")
            self.assertTrue(slicer.util.saveScene(path))
            slicer.mrmlScene.Clear(0)
            slicer.util.loadScene(path)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
        slicer.app.processEvents()

        def getNames(className):
            return [node.GetName() for node in slicer.util.getNodesByClass(className) if node.GetName().startswith("Calcium")]
        self.assertEqual(self.widget.volumeNode.GetName(), "saved")
        self.assertEqual(self.getRows(), [])
        self.assertEqual(getNames("vtkMRMLModelNode") + getNames("vtkMRMLLabelMapVolumeNode"), [])
        self.assertEqual(getNames("vtkMRMLMarkupsROINode"), ["Calcium ROI"])
        self.widget.updateButton.click()
        self.assertEqual(len(self.getRows()), 4)
        self.assertEqual(getNames("vtkMRMLModelNode"), ["Calcium lesion {}".format(i) for i in range(1, 5)])

    def test_transformedVolume(self):
        """ The position of the volume does not modify the scores, and the models are displayed over the volume """
        volume = self.createVolumeWith4Lesions("moved")
        self.update(volume)
        rows = self.getRows()
        transform = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        matrix = vtk.vtkMatrix4x4()
        matrix.SetElement(0, 3, 100)
        transform.SetMatrixTransformToParent(matrix)
        volume.SetAndObserveTransformNodeID(transform.GetID())
        self.assertIn("have changed", self.widget.statusLabel.text)
        self.widget.roiNode.SetXYZ(124.75, 24.75, 58.5)
        self.widget.updateButton.click()
        self.assertEqual(self.getRows(), rows)
        bounds = [0] * 6
        self.widget.modelNodes[0].GetRASBounds(bounds)
        self.assertAlmostEqual(bounds[0], 124.75, delta=0.01)

    def test_nonLinearTransform(self):
        """ A CT with variable slice spacing has a non-linear transform. The user knows why it cannot be used, and how to solve it """
        volume = self.createVolumeWith4Lesions("variable")
        # Displacement of 1 mm in S for the whole volume
        image = vtk.vtkImageData()
        image.SetDimensions(5, 5, 5)
        image.SetSpacing(100, 100, 100)
        image.SetOrigin(-200, -200, -200)
        image.AllocateScalars(vtk.VTK_DOUBLE, 3)
        for component, value in enumerate((0, 0, 1)):
            image.GetPointData().GetScalars().FillComponent(component, value)
        displacement = slicer.vtkOrientedGridTransform()
        displacement.SetDisplacementGridData(image)
        transform = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLGridTransformNode", "acquisition")
        transform.SetAndObserveTransformToParent(displacement)

        messages = []
        warningDisplay = slicer.util.warningDisplay
        slicer.util.warningDisplay = lambda text, *args, **kwargs: messages.append(text)
        try:
            for node, name in ((volume, "variable"), (self.widget.roiNode, "Calcium ROI")):
                self.update(volume)
                self.assertEqual((len(self.getRows()), messages), (4, []))
                node.SetAndObserveTransformNodeID(transform.GetID())
                self.assertIn("have changed", self.widget.statusLabel.text)
                self.widget.updateButton.click()
                self.assertEqual((self.getRows(), len(messages)), ([], 1))
                self.assertIsNone(self.widget.resultsState)
                self.assertIn(name, messages[0])
                self.assertIn("non-linear transform (\"acquisition\")", messages[0])
                node.SetAndObserveTransformNodeID(None)
                messages.clear()
        finally:
            slicer.util.warningDisplay = warningDisplay

        # The volume can be used after following the instructions
        volume.SetAndObserveTransformNodeID(transform.GetID())
        self.assertTrue(volume.HardenTransform())
        self.update(volume)
        self.assertEqual(len(self.getRows()), 4)

    def test_sceneCloseAndCleanup(self):
        """ The module works after closing the scene, and it does not leave temporary nodes or observers """
        self.update(self.createVolumeWith4Lesions("first"))
        self.check(0)
        slicer.mrmlScene.Clear(0)
        self.assertEqual((self.getRows(), self.getTotals()), ([], [0, 0, 0]))
        self.widget.updateButton.click()
        volume = self.createVolumeWith4Lesions("second")
        self.update(volume)
        log = slicer.app.errorLogModel()
        entries = log.logEntryCount()
        self.widget.updateButton.click()
        slicer.app.processEvents()
        descriptions = [log.logEntryDescription(i) for i in range(entries, log.logEntryCount())]
        self.assertEqual([text for text in descriptions if "subject hierarchy node" in text or "Invalid scene" in text], [])
        self.assertEqual(len(self.getRows()), 4)
        # The user removes a model
        slicer.mrmlScene.RemoveNode(self.widget.modelNodes[1])
        self.check(1)
        self.assertEqual(self.getTotals(), [4, 2160, 12])

        self.widget.cleanup()
        for className, number in (("vtkMRMLScalarVolumeNode", 1), ("vtkMRMLLabelMapVolumeNode", 0)):
            self.assertEqual(len(slicer.util.getNodesByClass(className)), number, className)
        self.assertEqual([m.GetName() for m in slicer.util.getNodesByClass("vtkMRMLModelNode") if "Calcium" in m.GetName()], [])
        self.assertEqual(self.widget.Observations, [])
        # The new panel, like after reloading the module, uses the same ROI
        roi = slicer.util.getNodesByClass("vtkMRMLMarkupsROINode")
        self.widget = slicer.modules.cip_calciumscoring.createNewWidgetRepresentation().self()
        self.widget.inputSelector.setCurrentNode(volume)
        self.assertEqual([self.widget.roiNode], roi)

    def test_notice(self):
        """ The user always knows that it is not the standard score """
        self.assertIn("not the standard Agatston score", self.widget.noticeLabel.text)
        self.assertIn("not the standard Agatston score", slicer.modules.cip_calciumscoring.helpText)
        self.assertIn("non-standard", self.widget.reportsWidget.logic.columnsDict["AgatstonScore"])
        self.assertIn("not calibrated", self.widget.reportsWidget.logic.columnsDict["MassScore"])
