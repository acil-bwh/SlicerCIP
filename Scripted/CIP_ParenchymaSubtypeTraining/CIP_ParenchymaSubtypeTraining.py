import os, sys
import shutil
import tempfile
import xml.etree.ElementTree as et

import numpy as np
import vtk, qt, ctk, slicer
from slicer.ScriptedLoadableModule import *

from CIP.logic.SlicerUtil import SlicerUtil
from CIP.logic import geometry_topology_data as gtd

# The base module is in the same folder in the installed extension, but in another one when the module is loaded from the source code
_pointsLabellingPath_ = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "CIP_PointsLabelling")
if os.path.isdir(_pointsLabellingPath_) and _pointsLabellingPath_ not in sys.path:
    sys.path.insert(0, _pointsLabellingPath_)
from CIP_PointsLabelling import CIP_PointsLabelling, CIP_PointsLabellingWidget, CIP_PointsLabellingLogic
from CIP_ParenchymaSubtypeTrainingLogic.SubtypingParameters import SubtypingParameters


#
# CIP_ParenchymaSubtypeTraining

class CIP_ParenchymaSubtypeTraining(CIP_PointsLabelling):
    """Uses ScriptedLoadableModule base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent):
        ScriptedLoadableModule.__init__(self, parent)
        self.parent.title = "Parenchyma Subtype Training"
        self.parent.categories = SlicerUtil.CIP_ModulesCategory
        # CIP_PointsLabelling is used only as a python library, so the module itself does not have to be loaded in Slicer
        self.parent.dependencies = [SlicerUtil.CIP_ModuleName]
        self.parent.contributors = ["Jorge Onieva (jonieva@bwh.harvard.edu)", "Applied Chest Imaging Laboratory",
                                    "Brigham and Women's Hospital"]
        self.parent.helpText = """Training parenchyma subtypes done quickly by an expert<br>
        +A quick tutorial of the module can be found <a href='https://chestimagingplatform.org/files/chestimagingplatform/files/parenchymasubtypetraining_tutorial.pdf'>here</a>"""
        self.parent.acknowledgementText = SlicerUtil.ACIL_AcknowledgementText


#
# CIP_ParenchymaSubtypeTrainingWidget
#
class CIP_ParenchymaSubtypeTrainingWidget(CIP_PointsLabellingWidget):
    """Uses ScriptedLoadableModuleWidget base class, available at:
    https://github.com/Slicer/Slicer/blob/master/Base/Python/slicer/ScriptedLoadableModule.py
    """

    def __init__(self, parent):
        CIP_PointsLabellingWidget.__init__(self, parent)

    def _initLogic_(self):
        """Create a new logic object for the plugin"""
        self.logic = CIP_ParenchymaSubtypeTrainingLogic()

    def setup(self):
        """This is called one time when the module GUI is initialized
        """
        CIP_PointsLabellingWidget.setup(self)

        # Part of the GUI will be inherited. We just fill the radio buttons area
        # Radio buttons frame
        self.radioButtonsLayout = qt.QHBoxLayout(self.radioButtonsFrame)
        self.typesFrame = qt.QFrame()
        self.radioButtonsLayout.addWidget(self.typesFrame)
        self.typesLayout = qt.QVBoxLayout(self.typesFrame)

        labelsStyle = "font-weight: bold; margin: 0 0 10px 0px;"
        # Types Radio Buttons
        typesLabel = qt.QLabel("Select type")
        typesLabel.setStyleSheet(labelsStyle)
        self.typesLayout.addWidget(typesLabel)
        self.typesRadioButtonGroup = qt.QButtonGroup()
        for key in self.logic.params.mainTypes.keys():
            rbitem = qt.QRadioButton(self.logic.params.getMainTypeLabel(key))
            self.typesRadioButtonGroup.addButton(rbitem, key)
            self.typesLayout.addWidget(rbitem)
        self.typesRadioButtonGroup.buttons()[0].setChecked(True)

        # Subtypes Radio buttons
        # The content will be loaded dynamically every time the main type is modified
        self.subtypesFrame = qt.QFrame()
        self.radioButtonsLayout.addWidget(self.subtypesFrame)
        self.subtypesLayout = qt.QVBoxLayout(self.subtypesFrame)
        subtypesLabel = qt.QLabel("Select subtype")
        subtypesLabel.setStyleSheet(labelsStyle)
        self.subtypesLayout.addWidget(subtypesLabel)
        self.subtypesLayout.setAlignment(SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.subtypesRadioButtonGroup = qt.QButtonGroup()
        # Add all the subtypes (we will filter later in "updateState" function)
        for key in self.logic.params.subtypes.keys():
            # Build the description
            rbitem = qt.QRadioButton(self.logic.params.getSubtypeLabel(key))
            self.subtypesRadioButtonGroup.addButton(rbitem, key)
            self.subtypesLayout.addWidget(rbitem, SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.subtypesLayout.addStretch()

        # Region radio buttons
        self.regionsFrame = qt.QFrame()
        self.radioButtonsLayout.addWidget(self.regionsFrame)
        self.regionsLayout = qt.QVBoxLayout(self.regionsFrame)
        regionsLabel = qt.QLabel("Select region")
        regionsLabel.setStyleSheet(labelsStyle)
        self.regionsLayout.addWidget(regionsLabel)
        self.regionsLayout.setAlignment(SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.regionsLayout.setStretch(0, 0)
        self.regionsRadioButtonGroup = qt.QButtonGroup()
        self.regionsFrame = qt.QFrame()
        # Add all the regions
        for key in self.logic.params.regions.keys():
            # Build the description
            rbitem = qt.QRadioButton(self.logic.params.getRegionLabel(key))
            self.regionsRadioButtonGroup.addButton(rbitem, key)
            self.regionsLayout.addWidget(rbitem, SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.regionsLayout.addStretch()
        self.regionsRadioButtonGroup.buttons()[0].setChecked(True)

        # Artifact radio buttons (Add them to the same layout as the type)
        self.separatorLabel = qt.QLabel("------------")
        labelsStyle = "margin: 5px 0 5px 0;"
        self.separatorLabel.setStyleSheet(labelsStyle)
        self.typesLayout.addWidget(self.separatorLabel)
        self.artifactsLabel = qt.QLabel("Select artifact")
        labelsStyle = "font-weight: bold; margin: 15px 0 10px 0;"
        self.artifactsLabel.setStyleSheet(labelsStyle)
        self.typesLayout.addWidget(self.artifactsLabel)
        self.artifactsRadioButtonGroup = qt.QButtonGroup()
        for artifactId in self.logic.params.artifacts.keys():
            rbitem = qt.QRadioButton(self.logic.params.getArtifactLabel(artifactId))
            self.artifactsRadioButtonGroup.addButton(rbitem, artifactId)
            self.typesLayout.addWidget(rbitem)
        self.artifactsRadioButtonGroup.buttons()[0].setChecked(True)

        self.typesLayout.setAlignment(SlicerUtil.ALIGNMENT_VERTICAL_TOP)
        self.typesLayout.addStretch()

        # Connections
        self.typesRadioButtonGroup.connect("buttonClicked (QAbstractButton*)", self.__onTypesRadioButtonClicked__)
        self.subtypesRadioButtonGroup.connect("buttonClicked (QAbstractButton*)",
                                              self.__onSecondaryRadioButtonClicked__)
        self.regionsRadioButtonGroup.connect("buttonClicked (QAbstractButton*)", self.__onSecondaryRadioButtonClicked__)
        self.artifactsRadioButtonGroup.connect("buttonClicked (QAbstractButton*)",
                                               self.__onSecondaryRadioButtonClicked__)

        self.updateState()

    def updateState(self):
        """ Refresh the markups state, activate the right fiducials list node (depending on the
        current selected type) and creates it when necessary
        :return:
        """
        # Load the subtypes for this type
        subtypesDict = self.logic.getSubtypes(self.typesRadioButtonGroup.checkedId())

        # Hide/Show the subtypes for this type
        for b in self.subtypesRadioButtonGroup.buttons():
            id = self.subtypesRadioButtonGroup.id(b)
            if id in subtypesDict:
                b.show()
            else:
                b.hide()
        # Check first element by default
        self.subtypesRadioButtonGroup.buttons()[0].setChecked(True)

        # Set the correct state for fiducials
        self.activateSelectedTypes()

    def activateSelectedTypes(self):
        """ Overriden. Activate the list that corresponds to the types that are selected in the GUI """
        if self.currentVolumeLoaded is not None:
            typesList = (self.typesRadioButtonGroup.checkedId(), self.subtypesRadioButtonGroup.checkedId(),
                         self.regionsRadioButtonGroup.checkedId(), self.artifactsRadioButtonGroup.checkedId())
            self.logic.setActiveFiducialsListNode(self.currentVolumeLoaded, typesList)

    # def _getColorTable_(self):
    #     """ Color table for this module for a better labelmap visualization.
    #     This must be implemented by child classes"""
    #     colorTableNode = SlicerUtil.getNode("CIP_ILDClassification_ColorMap*")
    #     if colorTableNode is None:
    #         # Load the node from disk
    #         p = os.path.join(os.path.dirname(os.path.realpath(__file__)),
    #                          "Resources/CIP_ILDClassification_ColorMap.ctbl")
    #         colorTableNode = slicer.modules.colors.logic().LoadColorFile(p)
    #     return colorTableNode

    # def __onNewILDClassificationLabelmapLoaded__(self, labelmapNode, split1, split2):
    #     """ Load a new ILD classification labelmap volume.
    #     If the labelmap is a known labelmap type, set the right colors and opacity
    #     @param labelmapNode:
    #     """
    #     if SlicerUtil.isExtensionMatch(labelmapNode, "ILDClassificationLabelmap"):
    #         colorNode = self._getColorTable_()
    #         displayNode = labelmapNode.GetDisplayNode()
    #         displayNode.SetAndObserveColorNodeID(colorNode.GetID())
    #         # Change Opacity
    #         SlicerUtil.displayLabelmapVolume(labelmapNode.GetID())
    #         SlicerUtil.changeLabelmapOpacity(0.3)

    def __onTypesRadioButtonClicked__(self, button):
        """ One of the radio buttons has been pressed
        :param button:
        :return:
        """
        self.updateState()

    def __onSecondaryRadioButtonClicked__(self, button):
        """ One of the subtype radio buttons has been pressed
        :param button:
        :return:
        """
        self.activateSelectedTypes()


# CIP_ParenchymaSubtypeTrainingLogic
#
class CIP_ParenchymaSubtypeTrainingLogic(CIP_PointsLabellingLogic):
    def __init__(self):
        CIP_PointsLabellingLogic.__init__(self)
        self._params_ = SubtypingParameters()

    @property
    def _xmlFileExtensionKey_(self):
        """Overrriden. Key of the dictionary of file conventions that will be used in this module"""
        return "ParenchymaTrainingFiducialsXml"

    @property
    def params(self):
        """Overrriden. Params manager object"""
        if self._params_ is None:
            raise NotImplementedError("Object _params_ should be initialized in a child class")
        return self._params_

    def getSubtypes(self, typeId):
        """ Get all the subtypes for the specified type
        :param typeId: type id
        :return: Dictionary with Key=subtype_id and Value=tuple with subtypes features """
        return self.params.getSubtypes(typeId)

    def getTypeId(self, typesList):
        return typesList[0]

    def getSubtypeId(self, typesList):
        return typesList[1]

    def getRegionId(self, typesList):
        return typesList[2]

    def getArtifactId(self, typesList):
        return typesList[3]

    def getEffectiveType(self, typeId, subtypeId):
        """ Return the subtype id unless it's 0. In this case, return the main type id
        :param typeId:
        :param subtypeId:
        :return:
        """
        return typeId if subtypeId == 0 else subtypeId

    def _createFiducialsListNode_(self, nodeName, typesList):
        """ Overrriden. Create a fiducials node based on the types list specified.
        Depending on the child class, the number of types-subtypes will change, so every child class should
        have its own implementation
        :param nodeName: name of the fiducial node, created like Subtype_Region_Artifact  (Subtype could be a Main type)
        :param typesList: list of types
        :return: fiducials list node
        """
        fidListID = self.markupsLogic.AddNewFiducialNode(nodeName, slicer.mrmlScene)
        fidNode = slicer.mrmlScene.GetNodeByID(fidListID)
        displayNode = fidNode.GetDisplayNode()
        typeId = self.getTypeId(typesList)
        artifactId = self.getArtifactId(typesList)
        # The color will be based just in the main type and if it's an artifact
        displayNode.SetSelectedColor(self.params.getColor(typeId, artifactId))
        displayNode.SetTextScale(2)

        return fidNode

    def getListKey(self, typesList):
        """ Overriden. There is a list for each main type, region and artifact """
        return "{}_{}_{}".format(self.getTypeId(typesList), self.getRegionId(typesList), self.getArtifactId(typesList))

    def getTypesListFromListKey(self, listKey):
        """ Overriden. The subtype is not in the key of the list. It is "Any" by default """
        typeId, regionId, artifactId = [int(value) for value in listKey.split("_")]
        return (typeId, 0, regionId, artifactId)

    def getPointDescription(self, typesList):
        """ Overriden. EffectiveType_Region_Artifact """
        return "{}_{}_{}".format(self.getEffectiveType(self.getTypeId(typesList), self.getSubtypeId(typesList)),
                                 self.getRegionId(typesList), self.getArtifactId(typesList))

    def getPointMetadataFromFiducialDescription(self, description):
        """
        Overriden. Get the main metadata for a GeometryTopologyObject Point object (region, type, feature, description)
        from a fiducial description
        :param description: fiducial description
        :return: (region, type, feature, description) tuple for a point initialization
        """
        spl = description.split("_")
        typeId = int(spl[0])
        regionId = int(spl[1])
        artifactId = int(spl[2])
        # Point description will not be used
        return (regionId, typeId, artifactId, None)

    def getMarkupLabel(self, typesList):
        """
        Overriden. Get the text that will be displayed in the fiducial for the corresponding types-subtypes combination.
        The format is:
        TypeAbbreviation[-RegionAbbreviation][-Artifact]
        :param typesList: tuple (type-subtype-region-artifact)
        :return: label string for this fiducial
        """
        typeId = self.getTypeId(typesList)
        subtypeId = self.getSubtypeId(typesList)
        regionId = self.getRegionId(typesList)
        artifactId = self.getArtifactId(typesList)

        if subtypeId == 0:
            # No subtype. Just add the general type description
            typeLabel = self.params.getMainTypeAbbreviation(typeId)
        else:
            # Initials of the subtype
            typeLabel = self.params.getSubtypeAbbreviation(subtypeId)

        regionLabel = "-{}".format(self.params.getRegionAbbreviation(regionId)) if regionId != 0 else ""
        artifactLabel = "-{}".format(self.params.getArtifactAbbreviation(artifactId)) if artifactId != 0 else ""
        return typeLabel + regionLabel + artifactLabel

    def getTypesListFromXmlPoint(self, geometryTopologyDataPoint):
        """
        Overriden. Get a list of types that the module will use to operate from a Point object in a GeometryTopologyData object
        :param geometryTopologyDataPoint: GeometryTopologyData.Point object
        :return: tuple (typeId, subtypeId, artifactId)
        """
        subtype = geometryTopologyDataPoint.chest_type
        if subtype in list(self.params.mainTypes.keys()):
            # Main type. The subtype will be "Any"
            # KNOWN ISSUE (see Docs/KnownIssues.md): 86 is the code of the main type "Nodule" and also of the subtype "Nodule" of ILD.
            # The file has only one code, so an ILD nodule is always loaded as a Nodule
            mainType = subtype
            subtype = 0
        else:
            mainType = self.params.getMainTypeForSubtype(subtype)
            if mainType is None:
                # Code that is not used in this version. Keep it, so that the file does not change when it is saved
                mainType = subtype
                subtype = 0

        return (mainType, subtype, geometryTopologyDataPoint.chest_region, geometryTopologyDataPoint.feature_type)

class CIP_ParenchymaSubtypeTrainingTest(ScriptedLoadableModuleTest):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.skipped = []

    def setUp(self):
        """ Do whatever is needed to reset the state - typically a scene clear will be enough.
        """
        if slicer.util.mainWindow() is not None:
            # The tests create their own panel, and the one of the user would also react to the new volumes
            slicer.util.selectModule("Welcome")
        slicer.mrmlScene.Clear(0)
        self.folder = tempfile.mkdtemp(prefix="CIP_ParenchymaSubtypeTraining")
        SlicerUtil.setSettingsDataFolderOverride(os.path.join(self.folder, "data"))
        self.resultsSetting = slicer.app.settings().value("CIP_ParenchymaSubtypeTraining/SaveResultsDirectory")
        slicer.app.settings().remove("CIP_ParenchymaSubtypeTraining/SaveResultsDirectory")
        self.representation = None
        # Answer of the user to the questions
        self.answer = True
        self.questions = []

        def confirm(text, *args, **kwargs):
            self.questions.append(text)
            return self.answer
        self.originalConfirm = slicer.util.confirmYesNoDisplay
        slicer.util.confirmYesNoDisplay = confirm

    def tearDown(self):
        slicer.util.confirmYesNoDisplay = self.originalConfirm
        if self.representation is not None:
            self.representation.self().exit()
            self.representation.self().cleanup()
            self.representation.deleteLater()
        SlicerUtil.setSettingsDataFolderOverride(None)
        slicer.app.settings().remove("CIP_ParenchymaSubtypeTraining/SaveResultsDirectory")
        if self.resultsSetting is not None:
            SlicerUtil.setSetting("CIP_ParenchymaSubtypeTraining", "SaveResultsDirectory", self.resultsSetting)
        shutil.rmtree(self.folder, ignore_errors=True)

    ########## Aux methods
    def _createWidget(self):
        self.representation = slicer.modules.cip_parenchymasubtypetraining.createNewWidgetRepresentation()
        return self.representation.self()

    def _createVolume(self, name):
        # The volume is complete when it is added to the scene, like the ones that are loaded from a file
        volumeNode = slicer.vtkMRMLScalarVolumeNode()
        volumeNode.SetName(name)
        slicer.util.updateVolumeFromArray(volumeNode, np.full((20, 64, 64), -850, np.int16))
        return slicer.mrmlScene.AddNode(volumeNode)

    @staticmethod
    def _select(widget, typeId=None, subtypeId=None, regionId=None, artifactId=None):
        for group, value in ((widget.typesRadioButtonGroup, typeId), (widget.subtypesRadioButtonGroup, subtypeId),
                             (widget.regionsRadioButtonGroup, regionId), (widget.artifactsRadioButtonGroup, artifactId)):
            if value is not None:
                group.button(value).click()

    @staticmethod
    def _addPoint(widget, position):
        """ Add a point to the active list, like the user does with the mouse """
        node = slicer.mrmlScene.GetNodeByID(widget.logic.markupsLogic.GetActiveListID())
        node.AddControlPoint(*position)
        return node

    @staticmethod
    def _readPoints(filePath):
        """ [(type, region, feature, x, y, z)] """
        return [tuple(int(node.findtext(tag)) for tag in ("ChestType", "ChestRegion", "ImageFeature")) +
                tuple(float(value.text) for value in node.findall("Coordinate/value"))
                for node in et.parse(filePath).getroot().findall("Point")]

    ########## Tests
    def test_parameters(self):
        """ Codes of the types. They are the ones of ChestConventions.xml of the Chest Imaging Platform """
        logic = CIP_ParenchymaSubtypeTrainingLogic()
        for typesList, description, label in (
                ((84, 0, 0, 0), "84_0_0", "ILD"), ((84, 6, 4, 0), "6_4_0", "Ret-RSL"), ((4, 16, 8, 1), "16_8_1", "Mild CLE-LIL-Artifact"),
                ((1, 0, 58, 4), "1_58_4", "Normal-Trachea-Motion"), ((3, 100, 0, 0), "100_0_0", "VB")):
            self.assertEqual(logic.getPointDescription(typesList), description)
            self.assertEqual(logic.getMarkupLabel(typesList), label)
            self.assertEqual(logic.getPointMetadataFromFiducialDescription(description),
                             (typesList[2], typesList[1] or typesList[0], typesList[3], None))
        # All the points of an xml file go back to the same types, except the nodules (see getTypesListFromXmlPoint)
        for typeId in logic.params.mainTypes:
            for subtypeId in logic.getSubtypes(typeId):
                point = gtd.Point(5, logic.getEffectiveType(typeId, subtypeId), 0, [0, 0, 0])
                expected = (typeId, subtypeId, 5, 0) if (typeId, subtypeId) != (84, 86) else (86, 0, 5, 0)
                self.assertEqual(logic.getTypesListFromXmlPoint(point), expected)

    def test_workflow(self):
        """ Label the points of two volumes, save them and load them again """
        widget = self._createWidget()
        widget.enter()
        self.assertEqual(widget.saveResultsDirectoryButton.directory,
                         os.path.join(self.folder, "data", "CIP_ParenchymaSubtypeTraining", "results"))
        # There is nothing to save yet
        self.assertFalse(widget.saveResultsCurrentNode())
        volume1 = self._createVolume("case_10")
        self.assertEqual(widget.currentVolumeLoaded, volume1)
        self._select(widget, typeId=4)
        self._select(widget, subtypeId=16, regionId=4)
        self._addPoint(widget, (1, 2, 3))
        self._select(widget, subtypeId=17)
        node = self._addPoint(widget, (4, 5, 6))
        self._select(widget, typeId=84)     # The subtype is "Any" again
        self._addPoint(widget, (7, 8, 9))
        self.assertEqual([node.GetNthControlPointLabel(i) for i in range(2)], ["Mild CLE-RSL", "Mod CLE-RSL"])
        self.assertFalse(widget.logic.isVolumeSaved(volume1))

        # A new volume is displayed when it is loaded. Save the points of the first one
        volume2 = self._createVolume("case_11")
        self.assertEqual(len(self.questions), 2)    # Save the points and create the folder
        self.assertEqual(widget.currentVolumeLoaded, volume2)
        self.assertEqual(widget.volumeSelector.currentNode(), volume2)
        folder = widget.saveResultsDirectoryButton.directory
        expected = [(16, 4, 0, -1, -2, 3), (17, 4, 0, -4, -5, 6), (84, 4, 0, -7, -8, 9)]
        self.assertEqual(sorted(self._readPoints(os.path.join(folder, "case_10_parenchymaTraining.xml"))), expected)
        self.assertEqual((volume1.GetName(), volume2.GetName()), ("case_10", "case_11"))
        self.assertFalse(node.GetDisplayVisibility())
        self._select(widget, typeId=1, regionId=0, artifactId=4)
        self._addPoint(widget, (0, 0, 1))
        self.assertTrue(widget.saveResultsCurrentNode())
        self.assertEqual(sorted(os.listdir(folder)), ["case_10_parenchymaTraining.xml", "case_11_parenchymaTraining.xml"])
        self.assertEqual(self._readPoints(os.path.join(folder, "case_11_parenchymaTraining.xml")), [(1, 0, 4, 0, 0, 1)])

        # The points of the first volume are still there
        widget.volumeSelector.setCurrentNode(volume1)
        self.assertEqual(len(self.questions), 2)
        self.assertEqual(slicer.mrmlScene.GetNodeByID(volume1.GetID()), volume1)
        self.assertTrue(node.GetDisplayVisibility())
        self.assertTrue(widget.logic.isVolumeSaved(volume1))
        widget.removeLastFiducialButton.click()
        self.assertTrue(widget.saveResultsCurrentNode())
        self.assertEqual(sorted(self._readPoints(os.path.join(folder, "case_10_parenchymaTraining.xml"))), expected[:2])

        # Load a file. The new points have the types that are selected in the GUI, and not the ones of the file
        slicer.mrmlScene.Clear(0)
        self.assertIsNone(widget.currentVolumeLoaded)
        volume1 = self._createVolume("case_10")
        self._select(widget, typeId=3)
        self._select(widget, subtypeId=50, artifactId=0)
        self.assertTrue(widget.loadFiducialsFile(volume1, os.path.join(folder, "case_10_parenchymaTraining.xml")))
        self.assertTrue(widget.logic.isVolumeSaved(volume1))
        self._addPoint(widget, (10, 0, 0))
        self.assertTrue(widget.saveResultsCurrentNode())
        self.assertEqual(sorted(self._readPoints(os.path.join(folder, "case_10_parenchymaTraining.xml"))),
                         expected[:2] + [(50, 0, 0, -10, 0, 0)])
        # Wrong file
        self.assertFalse(widget.loadFiducialsFile(volume1, os.path.join(self.folder, "doesNotExist.xml")))

    def test_otherVolumeFile(self):
        """ Ask before replacing the file of another volume that has the same name, or before loading it """
        widget = self._createWidget()
        widget.enter()
        self._createVolume("case")
        self._addPoint(widget, (1, 2, 3))
        self.assertTrue(widget.saveResultsCurrentNode())
        filePath = os.path.join(widget.saveResultsDirectoryButton.directory, "case_parenchymaTraining.xml")
        points = self._readPoints(filePath)
        # In this case the image is added after creating the node
        otherVolume = slicer.util.addVolumeFromArray(np.zeros((8, 9, 10), np.int16), name="case")
        slicer.app.processEvents()
        self.assertEqual(widget.currentVolumeLoaded, otherVolume)
        otherVolume.SetName("case")
        self._addPoint(widget, (4, 5, 6))
        self.answer = False
        self.questions = []
        self.assertFalse(widget.loadFiducialsFile(otherVolume, filePath))
        self.assertFalse(widget.saveResultsCurrentNode())
        self.assertEqual(len(self.questions), 2)
        self.assertEqual(self._readPoints(filePath), points)
        self.assertFalse(widget.logic.isVolumeSaved(otherVolume))
        self.answer = True
        self.assertTrue(widget.saveResultsCurrentNode())
        self.assertEqual([point[3:] for point in self._readPoints(filePath)], [(-4, -5, 6)])
        self.assertEqual(len(os.listdir(os.path.dirname(filePath))), 2)
        # A file that cannot be read
        open(filePath, "w").close()
        self.answer = False
        self.assertFalse(widget.saveResultsCurrentNode())

    def test_failedSave(self):
        """ A failed save is not reported as success, and the points are not lost """
        widget = self._createWidget()
        widget.enter()
        volume1 = self._createVolume("case")
        node = self._addPoint(widget, (1, 2, 3))
        # A file, and not a folder
        fileName = os.path.join(self.folder, "file")
        open(fileName, "w").close()
        widget.saveResultsDirectoryButton.directory = os.path.join(fileName, "results")
        self.assertFalse(widget.saveResultsCurrentNode())
        self._createVolume("other")
        self.assertFalse(widget.logic.isVolumeSaved(volume1))
        self.assertEqual(slicer.mrmlScene.GetNodeByID(volume1.GetID()), volume1)
        self.assertEqual(node.GetNumberOfControlPoints(), 1)

    def test_unknownCodes(self):
        """ The codes of an old file that are not used in this version are not modified """
        logic = CIP_ParenchymaSubtypeTrainingLogic()
        volumeNode = self._createVolume("case")
        data = gtd.GeometryTopologyData()
        data.coordinate_system = data.LPS
        for region, chestType, feature in ((4, 97, 0), (1, 6, 0), (0, 4, 9)):
            data.add_point(gtd.Point(region, chestType, feature, [1, 2, 3]))
        filePath = os.path.join(self.folder, "old.xml")
        data.to_xml_file(filePath)
        logic.loadFiducialsXml(volumeNode, filePath)
        labels = [node.GetNthControlPointLabel(0) for node in logic.getFiducialsListNodes(volumeNode)]
        self.assertEqual(sorted(labels), ["Emphysema-Feature 9", "Ret-Region 1", "Type 97-RSL"])
        newFile = os.path.join(self.folder, "new.xml")
        logic.saveCurrentFiducials(newFile, volumeNode=volumeNode)
        self.assertEqual(self._readPoints(newFile), [(97, 4, 0, 1, 2, 3), (6, 1, 0, 1, 2, 3), (4, 0, 9, 1, 2, 3)])
        logic.removeObservers()

    def test_enterExitReload(self):
        """ The observers are removed when the module is closed, and the points are found when it is opened again """
        widget = self._createWidget()
        volumeNode = self._createVolume("case")
        interactionNode = slicer.app.applicationLogic().GetInteractionNode()
        widget.enter()
        self.assertEqual(widget.currentVolumeLoaded, volumeNode)
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.Place)
        node = self._addPoint(widget, (1, 2, 3))
        widget.exit()
        self.assertEqual(interactionNode.GetCurrentInteractionMode(), interactionNode.ViewTransform)
        # The volumes that are loaded while the user is in another module are not displayed
        self._createVolume("other")
        self.assertEqual(widget.currentVolumeLoaded, volumeNode)
        logic = widget.logic
        widget.cleanup()
        self.assertEqual((widget.observers, logic.Observations), ([], []))
        self.representation.deleteLater()

        widget = self._createWidget()
        widget.enter()
        widget.volumeSelector.setCurrentNode(volumeNode)
        self._select(widget, typeId=84, regionId=0, artifactId=0)
        self.assertEqual(self._addPoint(widget, (4, 5, 6)), node)
        # Each point is labelled once
        self.assertEqual([node.GetNthControlPointDescription(i) for i in range(2)], ["84_0_0"] * 2)
        self.assertEqual(len(widget.logic.addedPoints), 1)

    def test_mouse(self):
        """ Add points with the mouse """
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            self.skipped.append("test_mouse (it needs the main window)")
            return
        SlicerUtil.changeLayoutToFourUp()
        widget = self._createWidget()
        volumeNode = self._createVolume("case")
        widget.enter()
        SlicerUtil.centerAllVolumes()
        slicer.app.processEvents()
        interactor = layoutManager.sliceWidget("Red").sliceView().interactor()
        width, height = interactor.GetSize()
        xyToRas = slicer.mrmlScene.GetNodeByID("vtkMRMLSliceNodeRed").GetXYToRAS()
        clicked = []
        for i, (typeId, regionId) in enumerate(((4, 0), (3, 7), (4, 0))):
            self._select(widget, typeId=typeId, regionId=regionId)
            x = width // 2 + 10 * i
            interactor.SetEventInformation(x, height // 2)
            interactor.EnterEvent()
            interactor.MouseMoveEvent()
            slicer.app.processEvents()
            # The point that follows the mouse is not saved
            self.assertEqual(len(widget.logic._getPoints_(volumeNode)), i)
            clicked.append((typeId, regionId) + xyToRas.MultiplyPoint((x, height // 2, 0, 1))[:3])
            interactor.LeftButtonPressEvent()
            interactor.LeftButtonReleaseEvent()
            slicer.app.processEvents()
        self.assertTrue(widget.saveResultsCurrentNode())
        points = self._readPoints(os.path.join(widget.saveResultsDirectoryButton.directory, "case_parenchymaTraining.xml"))
        self.assertEqual(len(points), 3)
        for typeId, regionId, r, a, s in clicked:
            distances = [np.linalg.norm(np.subtract(point[3:], (-r, -a, s))) for point in points if point[:2] == (typeId, regionId)]
            self.assertLess(min(distances), 1e-2)
