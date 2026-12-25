import vtk, qt, ctk, slicer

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
    def haveSameGeometry(volume1, volume2):
        """ True if two volumes have the same voxels in the same positions """
        if volume1.GetImageData() is None or volume2.GetImageData() is None \
                or volume1.GetImageData().GetDimensions() != volume2.GetImageData().GetDimensions() \
                or volume1.GetTransformNodeID() != volume2.GetTransformNodeID():
            return False
        matrices = [vtk.vtkMatrix4x4(), vtk.vtkMatrix4x4()]
        volume1.GetIJKToRASMatrix(matrices[0])
        volume2.GetIJKToRASMatrix(matrices[1])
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

        temporaryNodes = []
        try:
            for name, node in fiducials.items():
                parameters[name] = self.createCLIPointList(node, labelVolume)
                temporaryNodes.append(parameters[name])
            SlicerUtil.runCLI(self.CLI_NAME, parameters)
        finally:
            for node in temporaryNodes:
                slicer.mrmlScene.RemoveNode(node)
        outputVolume.SetAndObserveTransformNodeID(labelVolume.GetTransformNodeID())
        selectionNode = slicer.app.applicationLogic().GetSelectionNode()
        selectionNode.SetReferenceActiveLabelVolumeID(outputVolume.GetID())
        outputVolume.SetName(CTNode.GetName() + "_interactiveLobeSegmentation")
        CTNode.SetNodeReferenceID(self.LUNG_LABELMAP_REFERENCE_ROLE, labelVolume.GetID())
        CTNode.SetNodeReferenceID(self.LOBES_REFERENCE_ROLE, outputVolume.GetID())
        slicer.app.applicationLogic().PropagateLabelVolumeSelection(0)
        return outputVolume
