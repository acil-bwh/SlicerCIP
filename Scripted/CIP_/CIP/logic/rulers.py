"""
Rulers (vtkMRMLMarkupsLineNode) that belong to a volume.
This replaces the rulers of the Annotations module, that was removed from Slicer.
"""
import logging
import re

import slicer
import vtk


class VolumeRulers(object):
    """ Create, search and manage the rulers of a module.
    Each ruler is identified by the volume, the module that owns it, and its role ("PA", "AL_3"...). The name of the nodes is
    only used to display it, so there can be rulers with the same name in several volumes.
    All the methods accept a volume node or the id of the volume.

    Example:
        self.rulers = VolumeRulers("CIP_PAARatio", "PAA ratio rulers")
        node = self.rulers.startPlacement(volumeId, "PA")       # The user has to click the two ends
        self.rulers.addObserver(node, self.onRulerUpdated)
        ...
        length = self.rulers.getLength(self.rulers.find(volumeId, "PA"))      # None if it is not complete
    """
    OWNER_ATTRIBUTE = "CIP.Ruler.Owner"
    ROLE_ATTRIBUTE = "CIP.Ruler.Role"
    VOLUME_REFERENCE_ROLE = "CIP.Ruler.Volume"
    LINE_CLASS = "vtkMRMLMarkupsLineNode"

    def __init__(self, owner, folderName=None):
        """
        :param owner: name of the module that owns the rulers. It is saved with the scene, so it should not be changed
        :param folderName: name of the folder that will contain the rulers in the Data module. By default, the owner
        """
        self.owner = owner
        self.folderName = folderName if folderName else owner
        self.__observers__ = []

    ########## Search
    @staticmethod
    def __getVolumeID__(volume):
        if volume is None or isinstance(volume, str):
            return volume or None
        return volume.GetID()

    def findAll(self, volume=None):
        """ Get a list with all the rulers of this module
        :param volume: volume node or id. If it is None, get the rulers of all the volumes. An empty id is no volume, so it has no rulers
        """
        if isinstance(volume, str) and not volume:
            return []
        volumeID = self.__getVolumeID__(volume)
        nodes = []
        for node in slicer.util.getNodesByClass(self.LINE_CLASS):
            if node.GetAttribute(self.OWNER_ATTRIBUTE) == self.owner \
                    and (volumeID is None or node.GetNodeReferenceID(self.VOLUME_REFERENCE_ROLE) == volumeID):
                nodes.append(node)
        return nodes

    def find(self, volume, role):
        """ Get the ruler of a volume with a particular role
        :return: vtkMRMLMarkupsLineNode or None
        """
        if self.__getVolumeID__(volume) is None:
            return None
        for node in self.findAll(volume):
            if self.getRole(node) == role:
                return node
        return None

    def getRole(self, node):
        """ Role of a ruler """
        return node.GetAttribute(self.ROLE_ATTRIBUTE)

    def getRoles(self, volume):
        """ Roles of all the rulers of a volume """
        return [self.getRole(node) for node in self.findAll(volume)]

    def getVolume(self, node):
        """ Volume that a ruler belongs to """
        return node.GetNodeReference(self.VOLUME_REFERENCE_ROLE)

    ########## Create / remove
    def getOrCreate(self, volume, role, name=None, color=None, parentItemID=None):
        """ Get the ruler of a volume with a particular role, creating it (without points) if it does not exist
        :param volume: volume node or id
        :param role: identifier of the ruler for this volume and module
        :param name: text displayed in the ruler (by default, the role). Only for new rulers
        :param color: tuple of three values between 0 and 1. Only for new rulers
        :param parentItemID: folder of the Subject Hierarchy for the new ruler. By default, a folder next to the volume
        :return: tuple with the node and a boolean that indicates if the node has been created now
        """
        node = self.find(volume, role)
        if node is not None:
            return node, False
        node = slicer.mrmlScene.AddNewNodeByClass(self.LINE_CLASS, name if name else role)
        # The scene adds a suffix when there is a ruler with this name in another volume
        node.SetName(name if name else role)
        node.CreateDefaultDisplayNodes()
        if color is not None:
            self.setColor(node, color)
        try:
            self.adopt(node, volume, role, parentItemID)
        except ValueError:
            slicer.mrmlScene.RemoveNode(node)
            raise
        return node, True

    def adopt(self, node, volume, role, parentItemID=None):
        """ Make an existing line one of the rulers of this module
        :param node: vtkMRMLMarkupsLineNode
        See getOrCreate for the other parameters
        """
        volumeID = self.__getVolumeID__(volume)
        volumeNode = slicer.mrmlScene.GetNodeByID(volumeID) if volumeID else None
        if volumeNode is None:
            raise ValueError("The volume {} of the ruler {} is not in the scene".format(volume, role))
        shNode = slicer.mrmlScene.GetSubjectHierarchyNode()
        folder = parentItemID if parentItemID else self.__getFolder__(volumeNode)
        node.SetAttribute(self.OWNER_ATTRIBUTE, self.owner)
        node.SetAttribute(self.ROLE_ATTRIBUTE, role)
        node.SetNodeReferenceID(self.VOLUME_REFERENCE_ROLE, volumeID)
        shNode.SetItemParent(shNode.GetItemByDataNode(node), folder)

    def __getFolder__(self, volumeNode):
        """ Get the folder that contains the rulers of a volume, creating it if necessary """
        shNode = slicer.mrmlScene.GetSubjectHierarchyNode()
        for node in self.findAll(volumeNode):
            folder = shNode.GetItemParent(shNode.GetItemByDataNode(node))
            if shNode.GetItemAttribute(folder, self.OWNER_ATTRIBUTE) == self.owner:
                return folder
        parent = shNode.GetItemParent(shNode.GetItemByDataNode(volumeNode))
        folder = shNode.CreateFolderItem(parent if parent else shNode.GetSceneItemID(),
                                         "{} {}".format(volumeNode.GetName(), self.folderName))
        shNode.SetItemAttribute(folder, self.OWNER_ATTRIBUTE, self.owner)
        return folder

    def remove(self, node):
        """ Remove a ruler from the scene, and also its folder if it is empty """
        self.cancelPlacement(node)
        self.removeObservers(node)
        shNode = slicer.mrmlScene.GetSubjectHierarchyNode()
        folder = shNode.GetItemParent(shNode.GetItemByDataNode(node))
        slicer.mrmlScene.RemoveNode(node)
        if shNode.GetItemAttribute(folder, self.OWNER_ATTRIBUTE) == self.owner:
            children = vtk.vtkIdList()
            shNode.GetItemChildren(folder, children)
            if children.GetNumberOfIds() == 0:
                shNode.RemoveItem(folder)

    def removeAll(self, volume):
        """ Remove all the rulers of a volume """
        if self.__getVolumeID__(volume) is not None:
            for node in self.findAll(volume):
                self.remove(node)

    ########## Measurements
    @staticmethod
    def isComplete(node):
        """ True if the user has placed the two ends of the ruler """
        return node is not None and node.GetNumberOfDefinedControlPoints() == 2

    @staticmethod
    def getLength(node):
        """ Length in mm
        :param node: ruler or None
        :return: length, or None if the ruler does not exist or it does not have two points yet
        """
        return node.GetLineLengthWorld() if VolumeRulers.isComplete(node) else None

    @staticmethod
    def getEndpoints(node):
        """ RAS coordinates of the ends
        :return: tuple with two lists of 3 coordinates, or None if the ruler does not exist or it does not have two points yet
        """
        if not VolumeRulers.isComplete(node):
            return None
        start, end = [0.0] * 3, [0.0] * 3
        node.GetNthControlPointPositionWorld(0, start)
        node.GetNthControlPointPositionWorld(1, end)
        return start, end

    @staticmethod
    def setEndpoints(node, start, end):
        """ Set the RAS coordinates of the ends (only the first 3 values of each one are used) """
        wasModifying = node.StartModify()
        node.SetLineStartPositionWorld(list(start)[:3])
        node.SetLineEndPositionWorld(list(end)[:3])
        node.EndModify(wasModifying)

    ########## Display
    @staticmethod
    def setColor(node, color):
        """ Change the color of a ruler
        :param color: tuple of three values between 0 and 1
        """
        node.CreateDefaultDisplayNodes()
        displayNode = node.GetDisplayNode()
        # The points of a regular ruler are always "selected"
        displayNode.SetSelectedColor(*color)
        displayNode.SetColor(*color)

    def setVisible(self, volume, visible):
        """ Show or hide all the rulers of a volume """
        if self.__getVolumeID__(volume) is not None:
            for node in self.findAll(volume):
                node.SetDisplayVisibility(visible)

    def hideAll(self):
        """ Hide the rulers of this module in all the volumes """
        for node in self.findAll():
            node.SetDisplayVisibility(False)

    ########## Interactive placement
    def startPlacement(self, volume, role, name=None, color=None, parentItemID=None):
        """ The user will place the two ends of the ruler with the mouse. If the ruler already exists, its points are removed.
        See getOrCreate for the parameters. The mouse goes back to the regular mode when the ruler is complete
        :return: vtkMRMLMarkupsLineNode
        """
        node, isNew = self.getOrCreate(volume, role, name, color, parentItemID)
        node.RemoveAllControlPoints()
        node.SetDisplayVisibility(True)
        applicationLogic = slicer.app.applicationLogic()
        selectionNode = applicationLogic.GetSelectionNode()
        # The class has to be set. Otherwise the first click would create a node of the last class that was used
        selectionNode.SetReferenceActivePlaceNodeClassName(self.LINE_CLASS)
        selectionNode.SetReferenceActivePlaceNodeID(node.GetID())
        applicationLogic.GetInteractionNode().SwitchToSinglePlaceMode()
        return node

    def isPlacing(self, node):
        """ True if the user is placing this ruler """
        applicationLogic = slicer.app.applicationLogic()
        interactionNode = applicationLogic.GetInteractionNode()
        return node is not None and interactionNode.GetCurrentInteractionMode() == interactionNode.Place \
            and applicationLogic.GetSelectionNode().GetActivePlaceNodeID() == node.GetID()

    def cancelPlacement(self, node):
        """ Go back to the regular mode of the mouse if the user was placing this ruler. The node is not removed """
        if self.isPlacing(node):
            slicer.app.applicationLogic().GetInteractionNode().SwitchToViewTransformMode()

    def removeIncomplete(self, volume=None):
        """ Remove the rulers whose placement was not finished
        :param volume: volume node or id. If it is None, for all the volumes
        """
        for node in self.findAll(volume):
            if not self.isComplete(node):
                self.remove(node)

    ########## Events
    def addObserver(self, node, callback):
        """ Call a function when the points of a ruler are placed, moved or removed.
        The function is also called while the user is still placing the ruler: use isComplete or getLength.
        :param node: ruler
        :param callback: function(node, event). If it was already observing this ruler, it is not added again
        """
        if any(n == node and c == callback for n, c, tag in self.__observers__):
            return
        for event in (slicer.vtkMRMLMarkupsNode.PointModifiedEvent, slicer.vtkMRMLMarkupsNode.PointPositionDefinedEvent,
                      slicer.vtkMRMLMarkupsNode.PointPositionUndefinedEvent, slicer.vtkMRMLMarkupsNode.PointRemovedEvent):
            self.__observers__.append((node, callback, node.AddObserver(event, callback)))

    def removeObservers(self, node=None):
        """ Remove the functions added with addObserver
        :param node: ruler. If it is None, for all the rulers. It should be called in the cleanup method of the module
        """
        remaining = []
        for n, callback, tag in self.__observers__:
            if node is None or n == node:
                n.RemoveObserver(tag)
            else:
                remaining.append((n, callback, tag))
        self.__observers__ = remaining


class LegacyRulersImporter(object):
    """ Scenes that were saved with old versions of the modules contain rulers of the Annotations module. Slicer converts them to
    vtkMRMLMarkupsLineNode when the scene is loaded, but the information about the volume is lost, because it was in the name of
    the parent hierarchy node. This class reads it before the conversion, and later identifies the lines, so that they are
    found by VolumeRulers.
    It must be created only once (it is done by the CIP_ module when Slicer starts).
    """
    # Suffix of the parent of the rulers (after the id of the volume)
    __SUFFIXES__ = {
        "_paaRulersNode": "CIP_PAARatio",
        "_rvlvRulersNode": "CIP_RVLVRatio",
        "_avRulersNode": "CIP_AVRatio",
    }
    __LESION_OWNER__ = "CIP_LesionModel"
    __VOLUME_ATTRIBUTE__ = "CIP.Ruler.LegacyVolumeID"

    def __init__(self, scene):
        self.__scene__ = scene
        self.__previousVolumeIDs__ = set()
        # The rulers are converted by an observer of the Markups logic with priority 10
        self.__tags__ = [
            scene.AddObserver(slicer.vtkMRMLScene.StartImportEvent, self.__onStartImport__),
            scene.AddObserver(slicer.vtkMRMLScene.EndImportEvent, self.__onBeforeConversion__, 20.0),
            scene.AddObserver(slicer.vtkMRMLScene.EndImportEvent, self.__onAfterConversion__, -20.0)
        ]

    def cleanup(self):
        for tag in self.__tags__:
            self.__scene__.RemoveObserver(tag)
        self.__tags__ = []

    def __onStartImport__(self, caller, event):
        self.__previousVolumeIDs__ = set(node.GetID() for node in slicer.util.getNodesByClass("vtkMRMLVolumeNode"))

    def __onBeforeConversion__(self, caller, event):
        """ Save the module, the volume and the role of each annotation ruler as attributes, that are kept in the conversion """
        for ruler in slicer.util.getNodesByClass("vtkMRMLAnnotationRulerNode"):
            hierarchyNode = slicer.vtkMRMLHierarchyNode.GetAssociatedHierarchyNode(self.__scene__, ruler.GetID())
            parent = hierarchyNode.GetParentNode() if hierarchyNode is not None else None
            if parent is None or not parent.GetName():
                continue
            owner, volumeID, role = self.__identify__(parent.GetName(), ruler.GetName())
            if owner is None:
                continue
            if volumeID is None:
                logging.warning("The volume of the ruler {} ({}) could not be identified. The ruler will be in the scene, "
                                "but it will not be used by {}".format(ruler.GetName(), parent.GetName(), owner))
                continue
            ruler.SetAttribute(VolumeRulers.OWNER_ATTRIBUTE, owner)
            ruler.SetAttribute(VolumeRulers.ROLE_ATTRIBUTE, role)
            ruler.SetAttribute(self.__VOLUME_ATTRIBUTE__, volumeID)

    def __identify__(self, parentName, rulerName):
        """ Get the module, volume id and role from the names used by the old versions of the modules.
        The volume is None if it cannot be identified without any doubt """
        importedVolumes = [node for node in slicer.util.getNodesByClass("vtkMRMLScalarVolumeNode")
                           if node.GetID() not in self.__previousVolumeIDs__]
        for suffix, owner in self.__SUFFIXES__.items():
            if parentName.endswith(suffix):
                savedID = parentName[:-len(suffix)]
                # The scene changes the ids when they are already in use
                volumeID = self.__scene__.GetChangedID(savedID) or savedID
                if volumeID not in [node.GetID() for node in importedVolumes]:
                    volumeID = None
                return owner, volumeID, rulerName
        match = re.match(r"^(.*)_Rulers_(\d+)$", parentName)
        if match and rulerName in ("W", "H", "D"):
            volumes = [node for node in importedVolumes if node.GetName() == match.group(1)]
            return self.__LESION_OWNER__, volumes[0].GetID() if len(volumes) == 1 else None, \
                "{}_{}".format(rulerName, match.group(2))
        return None, None, None

    def __onAfterConversion__(self, caller, event):
        for node in slicer.util.getNodesByClass(VolumeRulers.LINE_CLASS):
            volumeID = node.GetAttribute(self.__VOLUME_ATTRIBUTE__)
            if volumeID:
                node.RemoveAttribute(self.__VOLUME_ATTRIBUTE__)
                rulers = VolumeRulers(node.GetAttribute(VolumeRulers.OWNER_ATTRIBUTE))
                rulers.adopt(node, volumeID, node.GetAttribute(VolumeRulers.ROLE_ATTRIBUTE))
