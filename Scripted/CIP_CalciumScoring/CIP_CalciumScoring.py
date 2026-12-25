from collections import OrderedDict
import unittest
import vtk, qt, ctk, slicer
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
            xyz = [0,0,0]
            c=[0,0,0]
            slicer.vtkMRMLSliceLogic.GetVolumeRASBox(self.volumeNode,xyz,c)
            xyz[:]=[x*0.2 for x in xyz]
            currentROI = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsROINode", "Calcium ROI")
            currentROI.SetAttribute(self.ROI_ATTRIBUTE, "1")
            currentROI.SetNodeReferenceID(self.ROI_VOLUME_REFERENCE_ROLE, self.volumeNode.GetID())
            currentROI.SetXYZ(c)
            currentROI.SetRadiusXYZ(xyz)
            # Do not cover the lesions
            currentROI.CreateDefaultDisplayNodes()
            currentROI.GetDisplayNode().SetFillVisibility(False)
        self.setROINode(currentROI)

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
        :return: tuple (minI, maxI, minJ, maxJ, minK, maxK), or None if the ROI does not contain any voxel
        """
        extent = [0, -1, 0, -1, 0, -1]
        if not slicer.vtkSlicerCropVolumeLogic.GetVoxelBasedCropOutputExtent(self.roiNode, self.volumeNode, extent, True) \
                or any(extent[2 * i] > extent[2 * i + 1] for i in range(3)):
            return None
        return tuple(extent)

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
            slicer.mrmlScene.RemoveNode(m)
            if dnode is not None:
                slicer.mrmlScene.RemoveNode(dnode)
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
        if self.volumeNode and self.volumeNode.GetImageData() and self.roiNode:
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
                dnode = slicer.vtkMRMLModelDisplayNode()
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


class CIP_CalciumScoringTest(unittest.TestCase):
    """
    This is the test case for your scripted module.
    """

    def delayDisplay(self, message, msec=1000):
        """This utility method displays a small dialog and waits.
        This does two things: 1) it lets the event loop catch up
        to the state of the test so that rendering and widget updates
        have all taken place before the test continues and 2) it
        shows the user/developer/tester the state of the test
        so that we'll know when it breaks.
        """
        print(message)
        self.info = qt.QDialog()
        self.infoLayout = qt.QVBoxLayout()
        self.info.setLayout(self.infoLayout)
        self.label = qt.QLabel(message, self.info)
        self.infoLayout.addWidget(self.label)
        qt.QTimer.singleShot(msec, self.info.close)
        self.info.exec_()

    def setUp(self):
        """ Do whatever is needed to reset the state - typically a scene clear will be enough.
        """
        slicer.mrmlScene.Clear(0)
