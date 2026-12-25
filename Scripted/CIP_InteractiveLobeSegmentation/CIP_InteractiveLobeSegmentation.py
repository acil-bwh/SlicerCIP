import vtk, qt, ctk, slicer
import numpy as np

from slicer.ScriptedLoadableModule import *
from slicer.util import VTKObservationMixin

from CIP.logic.SlicerUtil import SlicerUtil, CLINotAvailableError, CLIExecutionError
from CIP.ui import PreProcessingWidget

#
# CIP_InteractiveLobeSegmentation
#
class CIP_InteractiveLobeSegmentation(ScriptedLoadableModule):
    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        parent.title = "Interactive Lobe Segmentation"  # TODO make this more human readable by adding spaces
        parent.categories = SlicerUtil.CIP_ModulesCategory
        parent.dependencies = [SlicerUtil.CIP_ModuleName]
        parent.contributors = [
            "Pietro Nardelli (UCC/SPL) and Applied Chest Imaging Laboratory, Brigham and Women's Hopsital"]
        parent.helpText = """
    Scripted loadable module for Interactive Lobe segmentation.<br>
    A quick tutorial of the module can be found <a href='https://chestimagingplatform.org/files/chestimagingplatform/files/interactivelobesegmentation_tutorial_pn.pdf'>here</a>
    """
        parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText
        self.parent = parent

#
# CIP_InteractiveLobeSegmentationWidget
#

class CIP_InteractiveLobeSegmentationWidget(ScriptedLoadableModuleWidget, VTKObservationMixin):
    def __init__(self, parent=None):
        ScriptedLoadableModuleWidget.__init__(self, parent)
        VTKObservationMixin.__init__(self)
        self.logic = CIP_InteractiveLobeSegmentationLogic()
        self.previousCTNode = None      # CT whose labelmaps are selected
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
            
    def enter(self):
        if self.CTSelector.currentNode() is None:
            # By default, work with the CT that is being displayed
            self.CTSelector.setCurrentNode(self.getDisplayedCT())
        if self.labelSelector.currentNode():
            SlicerUtil.displayLabelmapVolume(self.labelSelector.currentNode().GetID())

    def exit(self):
        SlicerUtil.displayLabelmapVolume(None)
        self.logic.stopPlacement()

    def getDisplayedCT(self):
        """ First volume that is displayed in the background of the slices, or None """
        for compositeNode in slicer.util.getNodesByClass("vtkMRMLSliceCompositeNode"):
            node = slicer.mrmlScene.GetNodeByID(compositeNode.GetBackgroundVolumeID() or "")
            if node is not None and node.GetClassName() == "vtkMRMLScalarVolumeNode" and not node.GetHideFromEditors():
                return node
        return None

    def setup(self):
        # Instantiate and connect widgets ...
        ScriptedLoadableModuleWidget.setup(self)

        #
        # Parameters Area
        #
        parametersCollapsibleButton = ctk.ctkCollapsibleButton()
        parametersCollapsibleButton.text = "Parameters"
        self.layout.addWidget(parametersCollapsibleButton)

        # Layout within the dummy collapsible button
        parametersFormLayout = qt.QFormLayout(parametersCollapsibleButton)
        parametersFormLayout.setVerticalSpacing(5)

        # 
        # Input volume selector
        #
        self.CTSelector = slicer.qMRMLNodeComboBox()
        self.CTSelector.nodeTypes = (("vtkMRMLScalarVolumeNode"), "")
        self.CTSelector.selectNodeUponCreation = False
        self.CTSelector.addEnabled = False
        self.CTSelector.removeEnabled = False
        self.CTSelector.noneEnabled = True
        self.CTSelector.showHidden = False
        self.CTSelector.showChildNodeTypes = False
        self.CTSelector.setMRMLScene(slicer.mrmlScene)
        self.CTSelector.setToolTip("Pick the CT image to work on.")
        parametersFormLayout.addRow("Input CT Volume: ", self.CTSelector)

        #
        # First input volume selector
        #
        self.labelSelector = slicer.qMRMLNodeComboBox()
        # self.labelSelector.nodeTypes = ( ("vtkMRMLScalarVolumeNode"), "" )
        # self.labelSelector.addAttribute( "vtkMRMLScalarVolumeNode", "LabelMap", 1 )
        self.labelSelector.nodeTypes = (("vtkMRMLLabelMapVolumeNode"), "")
        self.labelSelector.selectNodeUponCreation = True
        self.labelSelector.addEnabled = False
        self.labelSelector.removeEnabled = False
        self.labelSelector.noneEnabled = True
        self.labelSelector.showHidden = False
        self.labelSelector.showChildNodeTypes = False
        self.labelSelector.setMRMLScene(slicer.mrmlScene)
        self.labelSelector.setToolTip("Pick the label map to the algorithm.")
        parametersFormLayout.addRow("Label Map Volume: ", self.labelSelector)
        #
        # output volume selector
        #

        self.outputSelector = slicer.qMRMLNodeComboBox()
        # self.outputSelector.nodeTypes = ( ("vtkMRMLScalarVolumeNode"), "" )
        # self.outputSelector.addAttribute( "vtkMRMLScalarVolumeNode", "LabelMap", 1 )
        self.outputSelector.nodeTypes = (("vtkMRMLLabelMapVolumeNode"), "")
        self.outputSelector.selectNodeUponCreation = True
        self.outputSelector.addEnabled = True
        self.outputSelector.removeEnabled = True
        self.outputSelector.noneEnabled = True
        self.outputSelector.showHidden = False
        self.outputSelector.showChildNodeTypes = True
        self.outputSelector.setMRMLScene(slicer.mrmlScene)
        self.outputSelector.setToolTip("Pick the output to the algorithm.")
        self.outputSelector.baseName = 'Fissures Segmentation Volume'
        parametersFormLayout.addRow("Fissures Volume: ", self.outputSelector)
        
        self.preProcessingWidget = PreProcessingWidget(self.moduleName, parentWidget=self.parent)
        self.preProcessingWidget.setup()
        self.preProcessingWidget.filterApplication.hide()
        self.preProcessingWidget.enableFilterOptions(True)
        canCreateLabelmap = SlicerUtil.isCLIAvailable("GeneratePartialLungLabelMap")
        self.preProcessingWidget.enableFilteringFrame(canCreateLabelmap)
        self.preProcessingWidget.enableLMFrame(canCreateLabelmap)

        self.layoutCollapsibleButton = ctk.ctkCollapsibleButton()
        self.layoutCollapsibleButton.text = "Layout Selection"
        self.layoutCollapsibleButton.setChecked(False)
        self.layoutCollapsibleButton.setFixedWidth(600)
        self.layout.addWidget(self.layoutCollapsibleButton, 0, 4)
        self.layoutFormLayout = qt.QFormLayout(self.layoutCollapsibleButton)
        """spacer = ""
        for s in range( 20 ):
          spacer += " """
        # self.fiducialsFormLayout.setFormAlignment(4)

        self.layoutGroupBox = qt.QFrame()
        self.layoutGroupBox.setLayout(qt.QVBoxLayout())
        self.layoutGroupBox.setFixedHeight(86)
        self.layoutFormLayout.addRow(self.layoutGroupBox)

        self.buttonGroupBox = qt.QFrame()
        self.buttonGroupBox.setLayout(qt.QHBoxLayout())
        self.layoutGroupBox.layout().addWidget(self.buttonGroupBox)
        # self.layoutFormLayout.addRow(self.buttonGroupBox)

        #
        # Four-Up Button
        #
        self.fourUpButton = qt.QPushButton()
        self.fourUpButton.toolTip = "Four-up view."
        self.fourUpButton.enabled = True
        self.fourUpButton.setFixedSize(40, 40)
        fourUpIcon = qt.QIcon(":/Icons/LayoutFourUpView.png")
        self.fourUpButton.setIcon(fourUpIcon)
        self.buttonGroupBox.layout().addWidget(self.fourUpButton)
        
        #
        # Red Slice Button
        #
        self.redViewButton = qt.QPushButton()
        self.redViewButton.toolTip = "Red slice only."
        self.redViewButton.enabled = True
        self.redViewButton.setFixedSize(40, 40)
        redIcon = qt.QIcon(":/Icons/LayoutOneUpRedSliceView.png")
        self.redViewButton.setIcon(redIcon)
        self.buttonGroupBox.layout().addWidget(self.redViewButton)

        #
        # Yellow Slice Button
        #
        self.yellowViewButton = qt.QPushButton()
        self.yellowViewButton.toolTip = "Yellow slice only."
        self.yellowViewButton.enabled = True
        self.yellowViewButton.setFixedSize(40, 40)
        yellowIcon = qt.QIcon(":/Icons/LayoutOneUpYellowSliceView.png")
        self.yellowViewButton.setIcon(yellowIcon)
        self.buttonGroupBox.layout().addWidget(self.yellowViewButton)

        #
        # Green Slice Button
        #
        self.greenViewButton = qt.QPushButton()
        self.greenViewButton.toolTip = "Green slice only."
        self.greenViewButton.enabled = True
        self.greenViewButton.setFixedSize(40, 40)
        greenIcon = qt.QIcon(":/Icons/LayoutOneUpGreenSliceView.png")
        self.greenViewButton.setIcon(greenIcon)
        self.buttonGroupBox.layout().addWidget(self.greenViewButton)

        #
        # Buttons labels
        #
        self.labelsGroupBox = qt.QFrame()
        hBox = qt.QHBoxLayout()
        hBox.setSpacing(10)
        self.labelsGroupBox.setLayout(hBox)
        self.labelsGroupBox.setFixedSize(450, 26)
        self.layoutGroupBox.layout().addWidget(self.labelsGroupBox, 0, 4)

        fourUpLabel = qt.QLabel("   Four-up")
        # fourUpLabel.setFixedHeight(10)
        self.labelsGroupBox.layout().addWidget(fourUpLabel)

        redLabel = qt.QLabel("       Axial")
        self.labelsGroupBox.layout().addWidget(redLabel)

        yellowLabel = qt.QLabel("       Sagittal")
        self.labelsGroupBox.layout().addWidget(yellowLabel)

        greenLabel = qt.QLabel("          Coronal")
        self.labelsGroupBox.layout().addWidget(greenLabel)

        # Layout connections
        self.fourUpButton.connect('clicked()', self.onFourUpButton)
        self.redViewButton.connect('clicked()', self.onRedViewButton)
        self.yellowViewButton.connect('clicked()', self.onYellowViewButton)
        self.greenViewButton.connect('clicked()', self.onGreenViewButton)

        #
        # Fiducials Area        #

        self.groupBox = qt.QFrame()
        self.groupBox.setLayout(qt.QHBoxLayout())

        fiducialsCollapsibleButton = ctk.ctkCollapsibleButton()
        fiducialsCollapsibleButton.text = "Fiducials Selection"
        self.layout.addWidget(fiducialsCollapsibleButton)
        self.fiducialsFormLayout = qt.QFormLayout(fiducialsCollapsibleButton)
        self.fiducialsFormLayout.setVerticalSpacing(5)
        self.fiducialsFormLayout.addRow(self.groupBox)

        # Add fiducial lists button
        self.AddLeftListButton = qt.QPushButton("Left oblique fissure")
        self.AddLeftListButton.toolTip = "Place points in the left lung oblique fissure. Click again (or right click in the image) to finish."
        self.AddLeftListButton.setFixedHeight(40)
        self.AddLeftListButton.setCheckable(True)
        self.groupBox.layout().addWidget(self.AddLeftListButton)

        # Add fiducial lists button
        self.AddRight1ListButton = qt.QPushButton("Right oblique fissure")
        self.AddRight1ListButton.toolTip = "Place points in the right lung oblique fissure. Click again (or right click in the image) to finish."
        self.AddRight1ListButton.setFixedHeight(40)
        self.AddRight1ListButton.setCheckable(True)
        self.groupBox.layout().addWidget(self.AddRight1ListButton)

        # Add fiducial lists button
        self.AddRight2ListButton = qt.QPushButton("Right horizontal fissure")
        self.AddRight2ListButton.toolTip = "Place points in the right lung horizontal fissure. Click again (or right click in the image) to finish."
        self.AddRight2ListButton.setFixedHeight(40)
        self.AddRight2ListButton.setCheckable(True)
        self.groupBox.layout().addWidget(self.AddRight2ListButton)

        #
        # Apply Button
        #
        self.applyButton = qt.QPushButton("Apply")
        self.applyButton.toolTip = "Run the algorithm."
        self.applyButton.enabled = False
        self.applyButton.setFixedSize(150, 45)
        self.layout.addWidget(self.applyButton, 0, 4)
        # Reason why the button is disabled
        self.problemLabel = qt.QLabel()
        self.problemLabel.setWordWrap(True)
        self.layout.addWidget(self.problemLabel)

        #
        # Show Fiducials
        #
        self.fissureButtons = {"LO": self.AddLeftListButton, "RO": self.AddRight1ListButton, "RH": self.AddRight2ListButton}

        self.visualizationWidget = ILSVisualizationWidget(self.logic)
        self.fiducialsFormLayout.addRow(self.visualizationWidget.widget)

        # connections
        self.applyButton.connect('clicked(bool)', self.onApplyButton)
        self.CTSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onCTSelect)
        self.labelSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onSelect)
        self.outputSelector.connect("currentNodeChanged(vtkMRMLNode*)", self.onSelect)
        self.AddLeftListButton.connect('clicked()', self.onAddLeftListButton)
        self.AddRight1ListButton.connect('clicked()', self.onAddRight1ListButton)
        self.AddRight2ListButton.connect('clicked()', self.onAddRight2ListButton)

        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        self.addObserver(interactionNode, interactionNode.InteractionModeChangedEvent, self.updateFissureButtons)
        self.addObserver(slicer.app.applicationLogic().GetSelectionNode(), vtk.vtkCommand.ModifiedEvent, self.updateFissureButtons)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.NodeRemovedEvent, self.updatePoints)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndCloseEvent, self.updatePoints)
        self.addObserver(slicer.mrmlScene, slicer.mrmlScene.EndImportEvent, self.updatePoints)

        self.updatePoints()

        # Add vertical spacer
        self.layout.addStretch(1)

    def cleanup(self):
        self.CTSelector.disconnect("currentNodeChanged(vtkMRMLNode*)", self.onCTSelect)
        self.labelSelector.disconnect("currentNodeChanged(vtkMRMLNode*)", self.onSelect)
        self.outputSelector.disconnect("currentNodeChanged(vtkMRMLNode*)", self.onSelect)
        self.removeObservers()
        self.logic.stopPlacement()

    def updatePoints(self, caller=None, event=None):
        """ Display the points of the current CT, and hide the ones of the other CTs """
        if slicer.mrmlScene.IsClosing() or slicer.mrmlScene.IsImporting():
            # This function will be called again at the end
            return
        CTNode = self.CTSelector.currentNode()
        if CTNode is not None:
            self.logic.adoptOldPointLists(CTNode)
        self.logic.showOnlyPointLists(CTNode)
        self.removeObservers(self.onPointsModified)
        if CTNode is not None:
            for node in self.logic.getPointLists(CTNode):
                for event in (node.PointPositionDefinedEvent, node.PointPositionUndefinedEvent, node.PointRemovedEvent):
                    self.addObserver(node, event, self.onPointsModified)
        self.visualizationWidget.setCTNode(CTNode)
        self.updateFissureButtons()
        self.updateApplyButton()

    def onPointsModified(self, caller, event):
        self.visualizationWidget.updateTable()
        self.updateApplyButton()

    def updateFissureButtons(self, caller=None, event=None):
        """ The button of a fissure is pressed while the user is placing its points """
        CTNode = self.CTSelector.currentNode()
        currentFissure = self.logic.getFissureBeingPlaced(CTNode)
        for fissure, button in self.fissureButtons.items():
            button.enabled = CTNode is not None
            button.setChecked(fissure == currentFissure)

    def getProblem(self):
        """ Get the reason why it is not possible to segment the lobes
        :return: text for the user, or None if everything is ready
        """
        if not SlicerUtil.isCLIAvailable(self.logic.CLI_NAME):
            return "The lobes cannot be segmented because the program {} is not available. Please check that the Chest Imaging " \
                   "Platform extension was completely installed for this version of Slicer.".format(self.logic.CLI_NAME)
        CTNode = self.CTSelector.currentNode()
        if CTNode is None:
            return "Please select the input CT."
        labelNode = self.labelSelector.currentNode()
        if labelNode is None and not SlicerUtil.isCLIAvailable("GeneratePartialLungLabelMap"):
            return "Please select a lung label map. It cannot be created because the program GeneratePartialLungLabelMap is not " \
                   "available."
        outputNode = self.outputSelector.currentNode()
        if outputNode is not None:
            if outputNode is labelNode:
                return "The fissures volume cannot be the lung label map. Please select another one."
            otherCT = self.logic.getCTOfLabelmap(outputNode, excludedCT=CTNode)
            if otherCT is not None:
                return "The fissures volume {} belongs to the CT {}. Please select another one.".format(
                    outputNode.GetName(), otherCT.GetName())

        numberOfPoints = dict((fissure, self.logic.getNumberOfPoints(self.logic.getPointList(CTNode, fissure)))
                              for fissure in self.logic.FISSURES)
        if max(numberOfPoints.values()) == 0:
            return "Please place points in the fissures."
        for fissure, otherFissure in (("RO", "RH"), ("RH", "RO")):
            if numberOfPoints[fissure] == 0 and numberOfPoints[otherFissure] > 0:
                return "Please place fiducials on the {}. The lobes of the right lung need both fissures.".format(
                    self.logic.FISSURE_NAMES[fissure])
        for fissure, number in numberOfPoints.items():
            if 0 < number < self.logic.MINIMUM_POINTS:
                return "Please place at least {} points in the {}.".format(self.logic.MINIMUM_POINTS, self.logic.FISSURE_NAMES[fissure])
        return None

    def updateApplyButton(self):
        problem = self.getProblem()
        self.applyButton.enabled = problem is None
        self.applyButton.toolTip = problem or "Run the algorithm."
        self.problemLabel.setText(problem or "")
        self.problemLabel.setVisible(problem is not None)

    def onCTSelect(self, CTNode):
        self.logic.stopPlacement()
        self.updateVolumes(CTNode)
        self.updatePoints()
        SlicerUtil.displayBackgroundVolume(CTNode.GetID() if CTNode else None)

    def updateVolumes(self, CTNode):
        """ Select the lung labelmap and the result that belong to a CT, instead of the ones of the previous CT """
        labelNode = outputNode = None
        if CTNode is not None:
            labelNode = CTNode.GetNodeReference(self.logic.LUNG_LABELMAP_REFERENCE_ROLE)
            outputNode = CTNode.GetNodeReference(self.logic.LOBES_REFERENCE_ROLE)
            if self.previousCTNode is None:
                # The user could select the labelmap before the CT
                node = self.labelSelector.currentNode()
                if labelNode is None and self.logic.getCTOfLabelmap(node) is None:
                    labelNode = node
                node = self.outputSelector.currentNode()
                if outputNode is None and self.logic.getCTOfLabelmap(node) is None:
                    outputNode = node
        self.previousCTNode = None      # Do not modify the references of any CT while the selectors change
        self.labelSelector.setCurrentNode(labelNode)
        self.outputSelector.setCurrentNode(outputNode)
        self.previousCTNode = CTNode
        self.linkVolumes()

    def linkVolumes(self):
        """ Remember the labelmaps that are selected for the current CT """
        if self.previousCTNode is not None:
            for selector, role in ((self.labelSelector, self.logic.LUNG_LABELMAP_REFERENCE_ROLE),
                                   (self.outputSelector, self.logic.LOBES_REFERENCE_ROLE)):
                node = selector.currentNode()
                self.previousCTNode.SetNodeReferenceID(role, node.GetID() if node is not None else None)

    def onSelect(self):
        self.linkVolumes()
        self.layoutCollapsibleButton.setChecked(True)
        labelNode = self.labelSelector.currentNode()
        # The options to create a labelmap are used only if there is not one, and if it is possible to create it
        canCreateLabelmap = labelNode is None and SlicerUtil.isCLIAvailable("GeneratePartialLungLabelMap")
        self.preProcessingWidget.enableFilteringFrame(canCreateLabelmap)
        self.preProcessingWidget.enableLMFrame(canCreateLabelmap)
        SlicerUtil.displayLabelmapVolume(labelNode.GetID() if labelNode else None)
        if labelNode:
            SlicerUtil.changeLabelmapOpacity(0.5)
        self.updateApplyButton()

    def onFourUpButton(self):
        # If the user is placing points, it is possible to continue in the new layout
        layoutManager = slicer.app.layoutManager()
        layoutManager.setLayout(3)

    def onRedViewButton(self):
        # If the user is placing points, it is possible to continue in the new layout
        layoutManager = slicer.app.layoutManager()
        layoutManager.setLayout(6)

    def onYellowViewButton(self):
        # If the user is placing points, it is possible to continue in the new layout
        layoutManager = slicer.app.layoutManager()
        layoutManager.setLayout(7)

    def onGreenViewButton(self):
        # If the user is placing points, it is possible to continue in the new layout
        layoutManager = slicer.app.layoutManager()
        layoutManager.setLayout(8)

    def onAddLeftListButton(self):
        self.onFissureButton("LO")

    def onAddRight1ListButton(self):
        self.onFissureButton("RO")

    def onAddRight2ListButton(self):
        self.onFissureButton("RH")

    def onFissureButton(self, fissure):
        """ Start placing points of a fissure, or stop if the user was already doing it """
        CTNode = self.CTSelector.currentNode()
        start = self.logic.getFissureBeingPlaced(CTNode) != fissure
        self.logic.stopPlacement()
        if start:
            self.logic.startPlacement(CTNode, fissure)
        self.updatePoints()

    def onApplyButton(self):
        # The point that follows the mouse is not one of the points of the fissure
        self.logic.stopPlacement()
        problem = self.getProblem()
        if problem:
            slicer.util.warningDisplay(problem, windowTitle="Interactive Lobe Segmentation")
            return False
        CTNode = self.CTSelector.currentNode()
        newOutputNode = None
        try:
            if self.labelSelector.currentNode() is None:
                if self.preProcessingWidget.warningMessageForLM() != qt.QMessageBox.Yes:
                    slicer.util.warningDisplay("Please select a Lung Label Map.", windowTitle="Interactive Lobe Segmentation")
                    return False
                self.createLungLabelMap(CTNode)
            elif not self.logic.haveSameGeometry(CTNode, self.labelSelector.currentNode()):
                if not slicer.util.confirmYesNoDisplay("The lung label map {} does not have the same size or position as the CT {}. "
                                                       "Is it the label map of this CT?".format(
                                                           self.labelSelector.currentNode().GetName(), CTNode.GetName()),
                                                       windowTitle="Interactive Lobe Segmentation"):
                    return False

            self.showProgress("Segmenting Lobes...")
            outputNode = self.outputSelector.currentNode()
            if not outputNode:
                newOutputNode = outputNode = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode")
            self.logic.run(CTNode, self.labelSelector.currentNode(), outputNode)
            newOutputNode = None
        except (CLINotAvailableError, CLIExecutionError) as ex:
            slicer.util.errorDisplay(str(ex), windowTitle="Interactive Lobe Segmentation")
            return False
        finally:
            if newOutputNode is not None:
                # Do not leave an empty result
                slicer.mrmlScene.RemoveNode(newOutputNode)
            self.applyButton.text = "Apply"
            self.updateApplyButton()

        self.outputSelector.setCurrentNode(outputNode)
        if slicer.app.layoutManager() is not None:
            self.onFourUpButton()
        SlicerUtil.displayBackgroundVolume(CTNode.GetID())
        SlicerUtil.displayLabelmapVolume(outputNode.GetID())
        SlicerUtil.changeLabelmapOpacity(0.5)
        return True

    def showProgress(self, text):
        self.applyButton.enabled = False
        self.applyButton.text = text
        self.applyButton.repaint()
        slicer.app.processEvents()

    def createLungLabelMap(self, input_node):
        """Create the lung label map from the CT, or from the filtered CT if the user turned on the filter. The CT is not modified
        """
        if self.preProcessingWidget.isFilterEnabled:
            self.showProgress("Filtering...")
        volume = self.preProcessingWidget.getVolumeForLabelMap(input_node)

        self.showProgress("Creating Label Map...")
        label_node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", input_node.GetName() + '_partialLungLabelMap')
        try:
            self.preProcessingWidget.createPartialLM(volume, label_node)
        except Exception:
            slicer.mrmlScene.RemoveNode(label_node)
            raise
        label_node.SetAndObserveTransformNodeID(input_node.GetTransformNodeID())

        SlicerUtil.changeLabelmapOpacity(0.5)
        self.labelSelector.setCurrentNode(label_node)


class ILSVisualizationWidget(object):
    """
    A "QWidget"-like class that displays the points of the fissures of a CT
    """

    def __init__(self, logic):
        self.logic = logic
        self.CTNode = None

        self.widget = qt.QWidget()
        self.layout = qt.QFormLayout(self.widget)
        self.boxHolder = qt.QWidget()
        self.boxHolder.setLayout(qt.QVBoxLayout())
        self.layout.addRow(self.boxHolder)

        self.groupBox = qt.QFrame()
        self.groupBox.setLayout(qt.QHBoxLayout())

        self.fiducialsCollapsibleButton = ctk.ctkCollapsibleButton()
        self.fiducialsCollapsibleButton.text = "Show Fiducials"
        self.fiducialsCollapsibleButton.hide()
        self.fiducialsFormLayout = qt.QFormLayout(self.fiducialsCollapsibleButton)

        # Table Widget Definition
        self.tableWidget = qt.QTableWidget()
        self.tableWidget.sortingEnabled = False
        self.tableWidget.setColumnCount(3)
        self.tableWidget.setColumnWidth(0, 190)
        self.tableWidget.setColumnWidth(1, 190)
        self.tableWidget.setColumnWidth(2, 190)
        self.tableWidget.setMaximumWidth(590)
        self.tableWidget.setMinimumHeight(180)
        horizontalBar = self.tableWidget.horizontalScrollBar()
        horizontalBar.setDisabled(True)
        horizontalBar.hide()
        self.tableWidget.setHorizontalHeaderLabels(
            ["Left Oblique Fiducials", "Right Oblique Fiducials", "Right Horizontal Fiducials"])
        self.tableWidget.setSelectionBehavior(qt.QAbstractItemView.SelectItems)
        self.tableWidget.setSelectionMode(qt.QAbstractItemView.SingleSelection)
        self.tableWidget.setEditTriggers(qt.QAbstractItemView.NoEditTriggers)
        self.tableWidget.setContextMenuPolicy(qt.Qt.CustomContextMenu)
        self.tableWidget.customContextMenuRequested.connect(self.onRightClick)

        self.groupBox.layout().addWidget(self.tableWidget)

        self.fiducialsFormLayout.addWidget(self.groupBox)
        self.boxHolder.layout().addWidget(self.fiducialsCollapsibleButton)

        self.deletionGroupBox = qt.QFrame()
        self.deletionGroupBox.setLayout(qt.QHBoxLayout())
        self.fiducialsFormLayout.addWidget(self.deletionGroupBox)

        #
        # Delete Selected Fiducials Button
        #
        self.deleteButton = qt.QPushButton("Delete Selected Fiducial")
        self.deleteButton.toolTip = "Select a fiducial from the table and push this button to delete the selected fiducial from the scene."
        selectedIcon = qt.QIcon(":/Icons/MarkupsDelete.png")
        self.deleteButton.setIcon(selectedIcon)
        self.deleteButton.setFixedSize(220, 30)
        self.deletionGroupBox.layout().addWidget(self.deleteButton)
        self.deleteButton.connect('clicked(bool)', self.onDeleteOneFiducialButton)

        #
        # Delete All Fiducials Button
        #
        self.deleteAllButton = qt.QPushButton("Delete All Fiducials")
        self.deleteAllButton.toolTip = "Delete all the fissure fiducials of the current CT."
        allIcon = qt.QIcon(":/Icons/MarkupsDeleteAllRows.png")
        self.deleteAllButton.setIcon(allIcon)
        self.deleteAllButton.setFixedSize(220, 30)
        self.deletionGroupBox.layout().addWidget(self.deleteAllButton)
        self.deleteAllButton.connect('clicked(bool)', self.onDeleteAllButton)

    def setCTNode(self, CTNode):
        """ Display the points of a CT
        :param CTNode: volume node or None
        """
        self.CTNode = CTNode
        self.updateTable()

    def updateTable(self):
        """ Fill the table with the points that are in the scene: a column for each fissure """
        self.tableWidget.clearContents()
        pointLists = [self.logic.getPointList(self.CTNode, fissure) for fissure in self.logic.FISSURES]
        numberOfPoints = [self.logic.getNumberOfPoints(node) for node in pointLists]
        self.tableWidget.setRowCount(max(numberOfPoints))
        for column, node in enumerate(pointLists):
            for row, index in enumerate(self.logic.getPointIndexes(node)):
                item = qt.QTableWidgetItem(node.GetNthControlPointLabel(index))
                item.setToolTip(node.GetName())
                self.tableWidget.setItem(row, column, item)
        hasPoints = max(numberOfPoints) > 0
        self.deleteButton.enabled = hasPoints
        self.deleteAllButton.enabled = hasPoints
        self.fiducialsCollapsibleButton.setVisible(hasPoints)

    def onDeleteOneFiducialButton(self):
        selectedItem = self.tableWidget.selectedItems()

        if not selectedItem:
            return

        item = selectedItem[0]
        node = self.logic.getPointList(self.CTNode, self.logic.FISSURES[item.column()])
        # The table is updated by the observers of the node
        node.RemoveNthControlPoint(self.logic.getPointIndexes(node)[item.row()])

    def onRightClick(self):
        menu = qt.QMenu()
        action = menu.addAction("Delete highlighted fiducial(s)")
        action.connect('triggered()', self.onDeleteOneFiducialButton)
        menu.addAction("Cancel")
        menu.exec_(qt.QCursor.pos())

    def onDeleteAllButton(self):
        if slicer.util.confirmYesNoDisplay("Delete all the fissure fiducials of the CT {}?".format(self.CTNode.GetName()),
                                           windowTitle="Interactive Lobe Segmentation"):
            self.logic.removePointLists(self.CTNode)


#
# CIP_InteractiveLobeSegmentationLogic
#

class CIP_InteractiveLobeSegmentationLogic(ScriptedLoadableModuleLogic):
    """This class should implement all the actual
    computation done by your module.  The interface
    should be such that other python code can import
    this class and make use of the functionality without
    requiring an instance of the Widget

    The points of each fissure are in a Markups point list that belongs to a CT. The lists are identified by their attributes, that
    are saved with the scene. The names ("LO", "RO" and "RH") are repeated in all the CTs, and they are only used to display them.
    """
    # Left oblique, right oblique and right horizontal
    FISSURES = ("LO", "RO", "RH")
    FISSURE_NAMES = {"LO": "left oblique fissure", "RO": "right oblique fissure", "RH": "right horizontal fissure"}
    FISSURE_ATTRIBUTE = "CIP.Fissure"
    CT_REFERENCE_ROLE = "CIP.Fissure.CT"
    POINT_LIST_CLASS = "vtkMRMLMarkupsFiducialNode"
    # Program that segments the lobes
    CLI_NAME = "SegmentLungLobes"
    # It ignores the fissures with less points
    MINIMUM_POINTS = 3
    # References from a CT to its labelmaps
    LUNG_LABELMAP_REFERENCE_ROLE = "CIP.LobeSegmentation.LungLabelMap"
    LOBES_REFERENCE_ROLE = "CIP.LobeSegmentation.Lobes"

    ########## Points
    def getPointLists(self, CTNode=None):
        """ Get the point lists that were created by this module
        :param CTNode: volume node. If it is None, get the lists of all the volumes
        :return: list of nodes
        """
        return [node for node in slicer.util.getNodesByClass(self.POINT_LIST_CLASS) if node.GetAttribute(self.FISSURE_ATTRIBUTE)
                and (CTNode is None or node.GetNodeReferenceID(self.CT_REFERENCE_ROLE) == CTNode.GetID())]

    def getPointList(self, CTNode, fissure):
        """ Get the point list of a fissure of a CT
        :param CTNode: volume node or None
        :param fissure: one of FISSURES
        :return: node, or None if it does not exist
        """
        if CTNode is None:
            return None
        for node in self.getPointLists(CTNode):
            if node.GetAttribute(self.FISSURE_ATTRIBUTE) == fissure:
                return node
        return None

    def getPointIndexes(self, node):
        """ Indexes of the points of a list that were already placed. While the user is placing points, there is also a temporary
        one that follows the mouse """
        if node is None:
            return []
        return [i for i in range(node.GetNumberOfControlPoints())
                if node.GetNthControlPointPositionStatus(i) == node.PositionDefined]

    def getNumberOfPoints(self, node):
        return len(self.getPointIndexes(node))

    def linkPointList(self, node, CTNode, fissure):
        node.SetAttribute(self.FISSURE_ATTRIBUTE, fissure)
        node.SetNodeReferenceID(self.CT_REFERENCE_ROLE, CTNode.GetID())

    def createList(self, CTNode, fissure):
        """ Get the point list of a fissure. If it does not exist, create an empty one
        :param CTNode: volume node
        :param fissure: one of FISSURES
        :return: node
        """
        node = self.getPointList(CTNode, fissure)
        if node is None:
            # The labels of the points are "LO-1", "LO-2"...
            node = slicer.mrmlScene.AddNewNodeByClass(self.POINT_LIST_CLASS, fissure)
            node.SetControlPointLabelFormat("%N-%d")
            node.CreateDefaultDisplayNodes()
            self.linkPointList(node, CTNode, fissure)
        return node

    def adoptOldPointLists(self, CTNode):
        """ The previous versions of this module identified the lists only by their name. When a scene of those versions is loaded,
        link the lists to the CT. Nothing is done if there are several volumes, because the CT of the points is unknown
        """
        volumes = [node for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
                   if not node.IsA("vtkMRMLLabelMapVolumeNode") and not node.GetHideFromEditors()]
        if volumes != [CTNode]:
            return
        for node in slicer.util.getNodesByClass(self.POINT_LIST_CLASS):
            name = node.GetName()
            if name in self.FISSURES and not node.GetAttribute(self.FISSURE_ATTRIBUTE) and node.GetNumberOfControlPoints() > 0 \
                    and node.GetNthControlPointLabel(0) == name + "-1" and self.getPointList(CTNode, name) is None:
                self.linkPointList(node, CTNode, name)

    def showOnlyPointLists(self, CTNode):
        """ Hide the points of the rest of CTs """
        for node in self.getPointLists():
            node.SetDisplayVisibility(CTNode is not None and node.GetNodeReferenceID(self.CT_REFERENCE_ROLE) == CTNode.GetID())

    def removePointLists(self, CTNode):
        """ Remove all the points of a CT. The rest of the markups of the scene are not modified """
        self.stopPlacement()
        for node in self.getPointLists(CTNode):
            slicer.mrmlScene.RemoveNode(node)

    def startPlacement(self, CTNode, fissure):
        """ The user will place points of a fissure with the mouse until stopPlacement is called or the mouse mode is changed """
        node = self.createList(CTNode, fissure)
        applicationLogic = slicer.app.applicationLogic()
        selectionNode = applicationLogic.GetSelectionNode()
        selectionNode.SetReferenceActivePlaceNodeClassName(self.POINT_LIST_CLASS)
        selectionNode.SetReferenceActivePlaceNodeID(node.GetID())
        applicationLogic.GetInteractionNode().SwitchToPersistentPlaceMode()
        return node

    def getFissureBeingPlaced(self, CTNode):
        """ Fissure of this CT where the user is placing points, or None """
        applicationLogic = slicer.app.applicationLogic()
        interactionNode = applicationLogic.GetInteractionNode()
        if CTNode is not None and interactionNode.GetCurrentInteractionMode() == interactionNode.Place:
            for node in self.getPointLists(CTNode):
                if node.GetID() == applicationLogic.GetSelectionNode().GetActivePlaceNodeID():
                    return node.GetAttribute(self.FISSURE_ATTRIBUTE)
        return None

    def stopPlacement(self):
        """ Go back to the regular mode of the mouse if the user was placing points of this module, and remove the empty lists """
        applicationLogic = slicer.app.applicationLogic()
        activePlaceNodeID = applicationLogic.GetSelectionNode().GetActivePlaceNodeID()
        interactionNode = applicationLogic.GetInteractionNode()
        for node in self.getPointLists():
            if node.GetID() == activePlaceNodeID and interactionNode.GetCurrentInteractionMode() == interactionNode.Place:
                interactionNode.SwitchToViewTransformMode()
            if self.getNumberOfPoints(node) == 0:
                slicer.mrmlScene.RemoveNode(node)

    ########## Segmentation
    def getCTOfLabelmap(self, labelNode, excludedCT=None):
        """ Get the CT that is using a labelmap, as the input or as the result
        :param excludedCT: do not search in this CT
        :return: volume node or None
        """
        if labelNode is not None:
            for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode"):
                if node is not excludedCT and labelNode.GetID() in (node.GetNodeReferenceID(self.LUNG_LABELMAP_REFERENCE_ROLE),
                                                                    node.GetNodeReferenceID(self.LOBES_REFERENCE_ROLE)):
                    return node
        return None

    @staticmethod
    def haveSameGeometry(volumeNode, labelmapNode):
        """ True if a volume and a labelmap have the same voxels in the same positions. The labelmap can also have no transform when the
        volume has one, because the files do not contain it """
        if volumeNode.GetImageData() is None or labelmapNode.GetImageData() is None \
                or volumeNode.GetImageData().GetDimensions() != labelmapNode.GetImageData().GetDimensions() \
                or (labelmapNode.GetTransformNodeID() and labelmapNode.GetTransformNodeID() != volumeNode.GetTransformNodeID()):
            return False
        matrices = [vtk.vtkMatrix4x4(), vtk.vtkMatrix4x4()]
        volumeNode.GetIJKToRASMatrix(matrices[0])
        labelmapNode.GetIJKToRASMatrix(matrices[1])
        return all(abs(matrices[0].GetElement(i, j) - matrices[1].GetElement(i, j)) < 0.001 for i in range(4) for j in range(4))

    def createCLIPointList(self, node, volume):
        """ Create a temporary list with the placed points of another list, in the coordinate system of a volume.
        The CLI does not know the transform of the volume and it would also use the points that are not placed yet """
        cliNode = slicer.mrmlScene.AddNewNodeByClass(self.POINT_LIST_CLASS, node.GetName())
        cliNode.SetHideFromEditors(True)
        cliNode.SetSaveWithScene(False)
        for i in self.getPointIndexes(node):
            position = [0.0, 0.0, 0.0]
            node.GetNthControlPointPositionWorld(i, position)
            volume.TransformPointFromWorld(position, position)
            cliNode.AddControlPoint(position)
        return cliNode

    def run(self, CTNode, labelVolume, outputVolume):
        """
        Run the actual algorithm
        :param CTNode: CT whose points will be used
        :param labelVolume: lung labelmap
        :param outputVolume: labelmap node where the lobes will be saved
        :return: outputVolume
        If the program is not available or it fails, a CLINotAvailableError or a CLIExecutionError is raised
        """
        parameters = {
            "inLabelMapFileName": labelVolume.GetID(),
            "outLabelMapFileName": outputVolume.GetID(),
        }

        fiducials = {}
        for name, fissure in (("leftObliqueFiducials", "LO"), ("rightObliqueFiducials", "RO"), ("rightHorizontalFiducials", "RH")):
            node = self.getPointList(CTNode, fissure)
            if self.getNumberOfPoints(node) > 0:
                fiducials[name] = node

        # A labelmap that was loaded from a file does not have the transform of its CT
        referenceNode = CTNode if self.haveSameGeometry(CTNode, labelVolume) else labelVolume
        temporaryNodes = []
        try:
            for name, node in fiducials.items():
                parameters[name] = self.createCLIPointList(node, referenceNode)
                temporaryNodes.append(parameters[name])
            SlicerUtil.runCLI(self.CLI_NAME, parameters)
        finally:
            for node in temporaryNodes:
                slicer.mrmlScene.RemoveNode(node)
        outputVolume.SetAndObserveTransformNodeID(referenceNode.GetTransformNodeID())
        selectionNode = slicer.app.applicationLogic().GetSelectionNode()
        selectionNode.SetReferenceActiveLabelVolumeID(outputVolume.GetID())
        outputVolume.SetName(CTNode.GetName() + "_interactiveLobeSegmentation")
        CTNode.SetNodeReferenceID(self.LUNG_LABELMAP_REFERENCE_ROLE, labelVolume.GetID())
        CTNode.SetNodeReferenceID(self.LOBES_REFERENCE_ROLE, outputVolume.GetID())
        slicer.app.applicationLogic().PropagateLabelVolumeSelection(0)
        return outputVolume


class CIP_InteractiveLobeSegmentationTest(ScriptedLoadableModuleTest):
    """ Tests with synthetic volumes.
    The programs that segment the lungs and the lobes are part of the Chest Imaging Platform and they could be missing, so they are
    ALWAYS replaced by simple functions: these tests check the data that they receive and the use of the result, not the segmentation
    """
    LEFT = ((1, 2, 3), (4, 5, 6), (7, 8, 10))
    RIGHT_OBLIQUE = ((11, 2, 3), (14, 5, 6), (17, 8, 10))
    RIGHT_HORIZONTAL = ((21, 2, 3), (24, 5, 6), (27, 8, 10))

    def setUp(self):
        slicer.mrmlScene.Clear(0)
        self.originalFunctions = (SlicerUtil.isCLIAvailable, SlicerUtil.runCLI)
        self.originalConfirm = slicer.util.confirmYesNoDisplay
        self.answer = True
        self.questions = []
        slicer.util.confirmYesNoDisplay = self.confirm
        self.missingCLIs = []
        self.failingCLIs = []
        self.calls = []
        SlicerUtil.isCLIAvailable = staticmethod(self.isCLIAvailable)
        SlicerUtil.runCLI = staticmethod(self.runCLI)
        self.widget = self.createWidget()

    def tearDown(self):
        self.widget.cleanup()
        SlicerUtil.isCLIAvailable, SlicerUtil.runCLI = [staticmethod(f) for f in self.originalFunctions]
        slicer.util.confirmYesNoDisplay = self.originalConfirm
        slicer.mrmlScene.Clear(0)

    ########## Tools
    def createWidget(self):
        return slicer.modules.cip_interactivelobesegmentation.createNewWidgetRepresentation().self()

    def confirm(self, text, *args, **kwargs):
        """ Replacement of the user, who answers the questions """
        self.questions.append(text)
        return self.answer

    def isCLIAvailable(self, name):
        if name in ("SegmentLungLobes", "GeneratePartialLungLabelMap"):
            return name not in self.missingCLIs
        return self.originalFunctions[0](name)

    def runCLI(self, name, parameters):
        """ Replacement of the programs that could be missing """
        if name in self.missingCLIs:
            raise CLINotAvailableError("{} is missing".format(name))
        if name in self.failingCLIs:
            raise CLIExecutionError("{} failed".format(name))
        if name == "GeneratePartialLungLabelMap":
            # The lung is everything under -500 HU
            ct = slicer.mrmlScene.GetNodeByID(parameters["ctFileName"])
            result = slicer.mrmlScene.GetNodeByID(parameters["outputLungMaskFileName"])
            array = (slicer.util.arrayFromVolume(ct) < -500).astype(np.int16)
        elif name == "SegmentLungLobes":
            ct = slicer.mrmlScene.GetNodeByID(parameters["inLabelMapFileName"])
            result = slicer.mrmlScene.GetNodeByID(parameters["outLabelMapFileName"])
            array = slicer.util.arrayFromVolume(ct) * 4
            # What the real program receives: all the points of the node in its own coordinates
            points = dict((key, [tuple(round(x, 3) for x in node.GetNthControlPointPosition(i))
                                 for i in range(node.GetNumberOfControlPoints())])
                          for key, node in parameters.items() if key.endswith("Fiducials"))
            self.calls.append((ct, points))
        else:
            self.originalFunctions[1](name, parameters)
            return
        ijkToRAS = vtk.vtkMatrix4x4()
        ct.GetIJKToRASMatrix(ijkToRAS)
        result.SetIJKToRASMatrix(ijkToRAS)
        slicer.util.updateVolumeFromArray(result, array)

    def createCT(self, name, origin=(0, 0, 0)):
        """ CT with a lung (-850 HU) of 10x10x10 voxels that has a small vessel (0 HU) """
        array = np.full((20, 30, 40), 40, np.int16)
        array[5:15, 10:20, 10:20] = -850
        array[10, 15, 15] = 0
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLScalarVolumeNode", name)
        node.SetOrigin(origin)
        slicer.util.updateVolumeFromArray(node, array)
        node.CreateDefaultDisplayNodes()
        return node

    def createLabelmap(self, ct, name):
        node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLabelMapVolumeNode", name)
        node.SetOrigin(ct.GetOrigin())
        slicer.util.updateVolumeFromArray(node, (slicer.util.arrayFromVolume(ct) < -500).astype(np.int16))
        return node

    def placePoints(self, fissure, points):
        """ Press the button of a fissure, place the points and press it again """
        self.widget.fissureButtons[fissure].click()
        node = slicer.mrmlScene.GetNodeByID(slicer.app.applicationLogic().GetSelectionNode().GetActivePlaceNodeID())
        for point in points:
            node.AddControlPoint(vtk.vtkVector3d(point))
        self.widget.fissureButtons[fissure].click()
        return node

    def getTable(self):
        table = self.widget.visualizationWidget.tableWidget
        return [[table.item(row, column).text() if table.item(row, column) else "" for column in range(3)]
                for row in range(table.rowCount)]

    def apply(self):
        self.assertTrue(self.widget.applyButton.enabled, self.widget.problemLabel.text)
        self.widget.applyButton.click()
        self.assertEqual(self.widget.applyButton.text, "Apply")

    ########## Tests
    def test_selector(self):
        """ The CTs can be selected, and the labelmaps cannot """
        ct = self.createCT("ct")
        self.createLabelmap(ct, "lungs")
        self.assertEqual(self.widget.CTSelector.nodeCount(), 1)
        self.assertEqual(self.widget.labelSelector.nodeCount(), 1)
        self.assertFalse(self.widget.AddLeftListButton.enabled)
        # The CT that is displayed is selected by default
        SlicerUtil.displayBackgroundVolume(ct.GetID())
        self.widget.enter()
        if slicer.app.layoutManager() is not None:
            self.assertIs(self.widget.CTSelector.currentNode(), ct)
        self.widget.CTSelector.setCurrentNode(ct)
        self.assertTrue(self.widget.AddLeftListButton.enabled)

    def test_segmentation(self):
        """ The program receives the points of each fissure, and the result belongs to the CT """
        # The other volumes that are displayed are not used
        SlicerUtil.displayBackgroundVolume(self.createCT("other").GetID())
        ct = self.createCT("case1")
        voxels = slicer.util.arrayFromVolume(ct).copy()
        self.widget.CTSelector.setCurrentNode(ct)
        labelmap = self.createLabelmap(ct, "any name")
        self.widget.labelSelector.setCurrentNode(labelmap)
        self.assertFalse(self.widget.applyButton.enabled)
        self.placePoints("LO", self.LEFT)
        self.apply()
        self.assertEqual(self.calls.pop(), (labelmap, {"leftObliqueFiducials": list(self.LEFT)}))
        result = self.widget.outputSelector.currentNode()
        self.assertEqual(result.GetName(), "case1_interactiveLobeSegmentation")
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(result), slicer.util.arrayFromVolume(labelmap) * 4)

        # The right lung needs two fissures
        self.placePoints("RO", self.RIGHT_OBLIQUE)
        self.assertFalse(self.widget.applyButton.enabled)
        self.assertIn("right horizontal fissure", self.widget.problemLabel.text)
        node = self.placePoints("RH", self.RIGHT_HORIZONTAL[:2])
        self.assertFalse(self.widget.applyButton.enabled)
        self.assertIn("at least 3 points", self.widget.problemLabel.text)
        self.placePoints("RH", self.RIGHT_HORIZONTAL[2:])
        # The point that follows the mouse is not used
        node.AddControlPoint(vtk.vtkVector3d(100, 100, 100))
        node.UnsetNthControlPointPosition(3)
        self.assertEqual(self.getTable(), [["LO-1", "RO-1", "RH-1"], ["LO-2", "RO-2", "RH-2"], ["LO-3", "RO-3", "RH-3"]])
        self.apply()
        self.assertEqual(self.calls.pop(), (labelmap, {"leftObliqueFiducials": list(self.LEFT),
                                                       "rightObliqueFiducials": list(self.RIGHT_OBLIQUE),
                                                       "rightHorizontalFiducials": list(self.RIGHT_HORIZONTAL)}))
        self.assertIs(self.widget.outputSelector.currentNode(), result)
        # There are not temporary lists in the scene, and the CT was not modified
        self.assertEqual(len(slicer.util.getNodesByClass("vtkMRMLMarkupsFiducialNode")), 3)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct), voxels)

        # A labelmap that does not match the CT has to be confirmed
        self.assertEqual(self.questions, [])
        self.answer = False
        result.SetOrigin(1, 0, 0)
        labelmap.SetOrigin(1, 0, 0)
        self.apply()
        self.assertEqual((self.calls, len(self.questions)), ([], 1))

        # The result cannot replace the input
        self.widget.outputSelector.setCurrentNode(labelmap)
        self.assertFalse(self.widget.applyButton.enabled)

    def test_pointsOfEachCT(self):
        """ The points, the labelmap and the result of a CT are never used for another one """
        ct1, ct2 = self.createCT("patient1"), self.createCT("patient2", (100, 0, 0))
        labelmap1, labelmap2 = self.createLabelmap(ct1, "lungs1"), self.createLabelmap(ct2, "lungs2")
        self.widget.CTSelector.setCurrentNode(ct1)
        self.widget.labelSelector.setCurrentNode(labelmap1)
        list1 = self.placePoints("LO", self.LEFT)
        self.apply()
        result1 = self.widget.outputSelector.currentNode()

        self.widget.CTSelector.setCurrentNode(ct2)
        self.assertEqual(self.getTable(), [])
        self.assertIsNone(self.widget.labelSelector.currentNode())
        self.assertIsNone(self.widget.outputSelector.currentNode())
        self.assertFalse(self.widget.applyButton.enabled)
        self.assertFalse(list1.GetDisplayVisibility())
        self.widget.labelSelector.setCurrentNode(labelmap2)
        self.placePoints("LO", self.RIGHT_OBLIQUE)
        self.widget.outputSelector.setCurrentNode(result1)
        self.assertFalse(self.widget.applyButton.enabled)
        self.assertIn("patient1", self.widget.problemLabel.text)
        self.widget.outputSelector.setCurrentNode(None)
        self.apply()
        self.assertEqual(self.calls[-1], (labelmap2, {"leftObliqueFiducials": list(self.RIGHT_OBLIQUE)}))
        self.assertIsNot(self.widget.outputSelector.currentNode(), result1)
        self.assertEqual(self.widget.outputSelector.currentNode().GetName(), "patient2_interactiveLobeSegmentation")

        # Go back to the first one
        self.widget.CTSelector.setCurrentNode(ct1)
        self.assertEqual(self.getTable(), [["LO-1", "", ""], ["LO-2", "", ""], ["LO-3", "", ""]])
        self.assertTrue(list1.GetDisplayVisibility())
        self.assertIs(self.widget.labelSelector.currentNode(), labelmap1)
        self.assertIs(self.widget.outputSelector.currentNode(), result1)
        self.assertEqual(result1.GetName(), "patient1_interactiveLobeSegmentation")
        self.apply()
        self.assertEqual(self.calls[-1], (labelmap1, {"leftObliqueFiducials": list(self.LEFT)}))

    def test_otherMarkups(self):
        """ The markups of other modules are neither modified nor used """
        ct = self.createCT("ct")
        self.widget.CTSelector.setCurrentNode(ct)
        landmarks = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsFiducialNode", "MyLandmarks")
        landmarks.AddControlPoint(vtk.vtkVector3d(1, 1, 1), "carina")
        slicer.app.applicationLogic().GetSelectionNode().SetReferenceActivePlaceNodeID(landmarks.GetID())
        node = self.placePoints("LO", self.LEFT)
        slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsLineNode", "MyLine")
        slicer.app.processEvents()
        self.assertEqual((landmarks.GetName(), landmarks.GetNthControlPointLabel(0)), ("MyLandmarks", "carina"))

        # Delete a point in the middle, and then all of them
        self.widget.visualizationWidget.tableWidget.setCurrentCell(1, 0)
        self.widget.visualizationWidget.deleteButton.click()
        self.assertEqual(self.getTable(), [["LO-1", "", ""], ["LO-3", "", ""]])
        self.assertEqual(node.GetNumberOfControlPoints(), 2)
        self.answer = False
        self.widget.visualizationWidget.deleteAllButton.click()
        self.assertEqual(len(self.getTable()), 2)
        self.answer = True
        self.widget.visualizationWidget.deleteAllButton.click()
        self.assertEqual(self.getTable(), [])
        self.assertEqual([n.GetName() for n in slicer.util.getNodesByClass("vtkMRMLMarkupsNode")], ["MyLandmarks", "MyLine"])
        self.assertEqual(landmarks.GetNumberOfControlPoints(), 1)

    def test_placement(self):
        """ State of the buttons and of the mouse """
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        self.widget.CTSelector.setCurrentNode(self.createCT("ct"))
        self.widget.AddLeftListButton.click()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.Place)
        self.assertEqual([b.checked for b in self.widget.fissureButtons.values()], [True, False, False])
        self.widget.AddRight1ListButton.click()
        self.assertEqual([b.checked for b in self.widget.fissureButtons.values()], [False, True, False])
        # The user stops with the mouse
        interactionNode.SwitchToViewTransformMode()
        self.assertEqual([b.checked for b in self.widget.fissureButtons.values()], [False, False, False])
        self.widget.AddRight2ListButton.click()
        self.widget.exit()
        self.assertNotEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.Place)
        # The empty lists are removed
        self.assertEqual(self.widget.logic.getPointLists(), [])

    def test_createLungLabelmap(self):
        """ The lung labelmap is created from the CT, or from the filtered CT if the user asks for it """
        ct = self.createCT("case1")
        voxels = slicer.util.arrayFromVolume(ct).copy()
        self.widget.CTSelector.setCurrentNode(ct)
        self.placePoints("LO", self.LEFT)
        self.answer = False
        self.apply()
        self.assertEqual((self.calls, len(self.questions)), ([], 1))
        self.assertIsNone(self.widget.labelSelector.currentNode())
        self.answer = True
        self.apply()
        labelmap = self.widget.labelSelector.currentNode()
        self.assertEqual(labelmap.GetName(), "case1_partialLungLabelMap")
        # 10x10x10 without the vessel
        self.assertEqual(slicer.util.arrayFromVolume(labelmap).sum(), 999)
        self.assertIs(self.calls[-1][0], labelmap)

        self.widget.labelSelector.setCurrentNode(None)
        self.widget.preProcessingWidget.filterOnRadioButton.setChecked(True)
        self.widget.preProcessingWidget.MedianFilterRadioButton.setChecked(True)
        self.apply()
        array = slicer.util.arrayFromVolume(self.widget.labelSelector.currentNode())
        # The vessel was removed by the filter
        self.assertEqual(array[10, 15, 15], 1)
        np.testing.assert_array_equal(slicer.util.arrayFromVolume(ct), voxels)
        self.assertEqual([n.GetName() for n in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode") if "Cloned" in n.GetName()], [])

    def test_transform(self):
        """ The points are sent in the coordinate system of the labelmap, and the result is over the CT """
        ct = self.createCT("moved")
        transform = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLLinearTransformNode")
        matrix = vtk.vtkMatrix4x4()
        matrix.SetElement(0, 3, 50)
        transform.SetMatrixTransformToParent(matrix)
        ct.SetAndObserveTransformNodeID(transform.GetID())
        self.widget.CTSelector.setCurrentNode(ct)
        self.placePoints("LO", [(x + 50, y, z) for x, y, z in self.LEFT])
        self.apply()
        self.assertEqual(self.calls[-1][1], {"leftObliqueFiducials": list(self.LEFT)})
        for node in (self.widget.labelSelector.currentNode(), self.widget.outputSelector.currentNode()):
            self.assertEqual(node.GetTransformNodeID(), transform.GetID())

        # The labelmap was loaded from a file, that does not contain the transform. It is not necessary to confirm it
        labelmap = self.createLabelmap(ct, "from a file")
        self.widget.labelSelector.setCurrentNode(labelmap)
        self.widget.outputSelector.setCurrentNode(None)
        del self.questions[:]
        self.apply()
        self.assertEqual(self.questions, [])
        self.assertEqual(self.calls[-1], (labelmap, {"leftObliqueFiducials": list(self.LEFT)}))
        self.assertEqual(self.widget.outputSelector.currentNode().GetTransformNodeID(), transform.GetID())

    def test_missingOrFailingPrograms(self):
        """ The user knows why the lobes cannot be segmented, and there are not empty results """
        ct = self.createCT("ct")
        self.widget.CTSelector.setCurrentNode(ct)
        self.placePoints("LO", self.LEFT)
        for name in ("SegmentLungLobes", "GeneratePartialLungLabelMap"):
            self.missingCLIs = [name]
            self.widget.updateApplyButton()
            self.assertFalse(self.widget.applyButton.enabled)
            self.assertIn(name, self.widget.problemLabel.text)
            self.assertIn(name, self.widget.applyButton.toolTip)
        self.missingCLIs = []
        self.widget.updateApplyButton()
        for name, numberOfLabelmaps in (("GeneratePartialLungLabelMap", 0), ("SegmentLungLobes", 1)):
            self.failingCLIs = [name]
            self.apply()
            self.assertEqual(len(slicer.util.getNodesByClass("vtkMRMLLabelMapVolumeNode")), numberOfLabelmaps)
            self.assertIsNone(self.widget.outputSelector.currentNode())
        self.assertEqual(self.calls, [])

    def test_scene(self):
        """ Save, close and load the scene, and reload the module """
        ct = self.createCT("saved")
        self.widget.CTSelector.setCurrentNode(ct)
        self.widget.labelSelector.setCurrentNode(self.createLabelmap(ct, "lungs"))
        node = self.placePoints("LO", self.LEFT)
        # The new panel, like after reloading the module, displays the same points
        self.widget.cleanup()
        self.assertEqual(self.widget.Observations, [])
        self.widget = self.createWidget()
        self.widget.CTSelector.setCurrentNode(ct)
        self.assertEqual(len(self.getTable()), 3)
        self.assertEqual(self.widget.labelSelector.currentNode().GetName(), "lungs")

        reference = (node.GetAttribute(self.widget.logic.FISSURE_ATTRIBUTE), node.GetNodeReferenceID(self.widget.logic.CT_REFERENCE_ROLE))
        self.assertEqual(reference, ("LO", ct.GetID()))
        self.widget.AddLeftListButton.click()
        slicer.mrmlScene.Clear(0)
        slicer.app.processEvents()
        self.assertEqual(self.getTable(), [])
        self.assertFalse(self.widget.AddLeftListButton.enabled)

        # Lists of the previous versions, that did not have a reference to the CT
        for name in ("LO", "MyPoints"):
            node = slicer.mrmlScene.AddNewNodeByClass("vtkMRMLMarkupsFiducialNode", name)
            node.AddControlPoint(vtk.vtkVector3d(1, 2, 3))
        self.widget.CTSelector.setCurrentNode(self.createCT("old"))
        self.assertEqual(self.getTable(), [["LO-1", "", ""]])
