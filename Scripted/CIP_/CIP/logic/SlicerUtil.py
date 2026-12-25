'''
Created on Feb 17, 2015
@author: Jorge Onieva
Common functions that can be useful in any Slicer module development
'''

import os
import os.path as path
import logging
from __main__ import slicer, vtk, qt
from . import Util


class CLINotAvailableError(RuntimeError):
    """ A CLI module is not available in this Slicer installation. The message can be shown to the user """
    pass


class CLIExecutionError(RuntimeError):
    """ The execution of a CLI module failed. The message can be shown to the user """
    pass


class SlicerUtil:
    #######################################
    #### Constants / Properties
    #######################################
    IsDevelopment = slicer.util.settingsValue('Developer/DeveloperMode', False, converter=slicer.util.toBool)

    CIP_MODULE_ROOT_DIR = os.path.realpath(os.path.dirname(os.path.realpath(__file__)) + '/../..')

    CIP_LIBRARY_ROOT_DIR = os.path.join(CIP_MODULE_ROOT_DIR, 'CIP')

    CIP_RESOURCES_DIR = os.path.join(CIP_LIBRARY_ROOT_DIR, 'ui', 'Resources')
    CIP_ICON_DIR = os.path.join(CIP_RESOURCES_DIR, 'Icons')

    ACIL_AcknowledgementText = """This work is funded by the National Heart, Lung, And Blood Institute of the National Institutes of Health under Award Number R01HL116931. 
        The content is solely the responsibility of the authors and does not necessarily represent the official views of the National Institutes of Health."""

    CIP_ModulesCategory = ["Chest Imaging Platform"]
    CIP_ModuleName = "CIP_"

    GIT_REPO_FOLDER = path.join(slicer.app.temporaryPath, 'CIP-Repo')
    GIT_REMOTE_URL = "https://github.com/acil-bwh/SlicerCIP.git"

    ACIL_LOGO_PATH = os.path.join(CIP_ICON_DIR, 'ACIL.png')

    # Aligment
    ALIGNMENT_HORIZONTAL_LEFT = 0x0001
    ALIGNMENT_HORIZONTAL_RIGHT = 0x0002
    ALIGNMENT_HORIZONTAL_CENTER = 0x0004
    ALIGNMENT_HORIZONTAL_JUSTIFY = 0x0008

    ALIGNMENT_VERTICAL_TOP = 0x0020
    ALIGNMENT_VERTICAL_BOTTOM = 0x0040
    ALIGNMENT_VERTICAL_CENTER = 0x0080

    # Preferred window selection order
    preferredWidgetKeysOrder = ("Red", "Yellow", "Green")


    #######################################
    #### Environment internals
    #######################################
    @staticmethod
    def getModuleFolder(moduleName):
        '''Get the folder where a python scripted module is physically stored'''
        path = os.path.dirname(slicer.util.getModule(moduleName).path)
        if (os.sys.platform == "win32"):
            path = path.replace("/", "\\")
        return path

    # Folder set with setSettingsDataFolderOverride (None: default folder)
    __settingsDataFolderOverride__ = None
    # Folders that have already been reported or checked in this session
    __settingsDataFoldersReported__ = set()
    __settingsDataFoldersMigrated__ = set()

    @staticmethod
    def setSettingsDataFolderOverride(folder):
        """ Use another base folder for the CIP data (results databases, etc.). Self tests must call this method with a
        temporary folder before building a widget, so that they never write in the database of the user.
        :param folder: full path, or None to come back to the default folder
        """
        SlicerUtil.__settingsDataFolderOverride__ = folder

    @staticmethod
    def getSettingsDataRootFolder():
        """ Base folder for the CIP data. It is next to the settings file of the user, so it does not depend on the Slicer
        version and it survives when Slicer is upgraded or removed.
        In testing mode (Slicer --testing) it is a temporary folder.
        :return: full path (the folder may not exist yet)
        """
        if SlicerUtil.__settingsDataFolderOverride__:
            return SlicerUtil.__settingsDataFolderOverride__
        if slicer.app.testingEnabled():
            return path.join(slicer.app.temporaryPath, "CIP-testing-{}".format(os.getpid()))
        return path.join(path.dirname(slicer.app.slicerUserSettingsFilePath), "CIP")

    @staticmethod
    def getSettingsDataFolder(moduleName=""):
        """ Get the full path of the folder where the data of a module are going to be stored, creating it if necessary.
        For instance, in Mac or Linux it is /Users/jonieva/.config/slicer.org/CIP/ModuleName
        If the folder cannot be created or written, the problem is logged and the path is returned anyway, so that the
        modules can still be opened. Use isFolderWritable to know if it is possible to save files.
        The first time, the databases (*.db) of the folders used by previous versions are copied. The other files that the modules
        saved in those folders are not copied (see getResultsDirectory).
        :param moduleName: name of the module (optional)
        :return: full path to the folder
        """
        root = SlicerUtil.getSettingsDataRootFolder()
        p = path.join(root, moduleName) if moduleName else root
        try:
            os.makedirs(p, exist_ok=True)
        except OSError as ex:
            if p not in SlicerUtil.__settingsDataFoldersReported__:
                SlicerUtil.__settingsDataFoldersReported__.add(p)
                logging.warning("The CIP data folder {} could not be created: {}".format(p, ex))
            return p

        if root not in SlicerUtil.__settingsDataFoldersMigrated__:
            SlicerUtil.__settingsDataFoldersMigrated__.add(root)
            for legacyFolder in SlicerUtil.getLegacySettingsDataFolders():
                SlicerUtil.copyLegacyDatabases(legacyFolder, root)
        return p

    @staticmethod
    def isFolderWritable(folder):
        """ Check, by creating a temporary file, if it is possible to write in a folder
        :param folder: full path
        :return: Boolean
        """
        import tempfile
        try:
            with tempfile.TemporaryFile(dir=folder):
                return True
        except OSError:
            return False

    @staticmethod
    def getLegacySettingsDataFolders():
        """ Folders where previous versions of SlicerCIP stored the results databases.
        They were next to the revision settings file, which is inside the Slicer application folder in recent versions,
        and next to the user settings of Slicer 4 in older ones.
        :return: list of full paths (most recent first). The folders may not exist. The list is empty in testing mode or when
        setSettingsDataFolderOverride is used, because the tests must not depend on the data of the user
        """
        if SlicerUtil.__settingsDataFolderOverride__ or slicer.app.testingEnabled():
            return []
        userFolder = path.dirname(path.dirname(slicer.app.slicerUserSettingsFilePath))
        return [path.join(path.dirname(slicer.app.slicerRevisionUserSettingsFilePath), "CIP"),
                path.join(userFolder, "www.na-mic.org", "CIP"),
                path.join(userFolder, "NA-MIC", "CIP")]

    @staticmethod
    def copyLegacyDatabases(legacyFolder, folder):
        """ Copy the results databases (*.db) of an old data folder to the current one. The original files are never modified,
        and a database that already exists in the current folder is never replaced.
        :param legacyFolder: folder used by a previous version (it may not exist)
        :param folder: current folder
        :return: list of files that were created
        """
        import glob, shutil
        copied = []
        if not path.isdir(legacyFolder) or path.realpath(legacyFolder) == path.realpath(folder):
            return copied
        for source in sorted(glob.glob(path.join(glob.escape(legacyFolder), "*.db"))):
            destination = path.join(folder, path.basename(source))
            if path.exists(destination):
                # The copy keeps the date of the original, so the original is newer only if it was modified after the copy
                if path.getmtime(source) > path.getmtime(destination):
                    logging.warning("{} contains results saved by a previous version that were not imported, because {} already exists"
                                    .format(source, destination))
                continue
            temporaryFile = destination + ".copying"
            try:
                shutil.copy2(source, temporaryFile)
                os.replace(temporaryFile, destination)
                copied.append(destination)
                logging.info("Results database copied from {} to {}".format(source, destination))
            except OSError as ex:
                logging.warning("The results database {} could not be copied to {}: {}".format(source, destination, ex))
                if path.exists(temporaryFile):
                    os.remove(temporaryFile)
        return copied

    @staticmethod
    def modulesDbPath():
        """
        Return the full path to the sqlite database that will store the information of all the modules
        :return: full path
        """
        return os.path.join(SlicerUtil.getSettingsDataFolder(), "CIP.db")

    @staticmethod
    def getResultsDirectory(moduleName, settingName="SaveResultsDirectory"):
        """ Get the folder where a module exports its results: the one that is stored in the settings of the user or, by default,
        the folder "results" in the data folder of the module.
        Previous versions stored their default folder in the settings, and that folder can be inside the Slicer application, where
        the files are lost when Slicer is upgraded. In that case the setting is replaced by the current default folder. The files
        are NOT copied, so the module has to tell the user where the old ones are.
        :param moduleName: name of the module
        :param settingName: name of the setting of the module
        :return: tuple (directory, previousDirectory). previousDirectory is None unless the setting has just been replaced and there
        are files in the old folder
        """
        default = path.join(SlicerUtil.getSettingsDataFolder(moduleName), "results")
        stored = SlicerUtil.settingGetOrSetDefault(moduleName, settingName, default)
        folders = stored.replace("\\", "/").rstrip("/").split("/")
        # Default folder of any previous version: [settings folder of Slicer]/CIP/[module]/results
        isOldDefault = folders[-3:] == ["CIP", moduleName, "results"] and len(folders) > 3 \
                       and folders[-4] in ("slicer.org", "www.na-mic.org", "NA-MIC")
        if not isOldDefault or path.realpath(stored) == path.realpath(default):
            return stored, None
        SlicerUtil.setSetting(moduleName, settingName, default)
        logging.warning("The results of {} will be saved in {} instead of {}".format(moduleName, default, stored))
        return default, stored if path.isdir(stored) and os.listdir(stored) else None

    @staticmethod
    def setSetting(moduleName, settingName, settingValue):
        '''Set the value of a setting in Slicer'''
        settingPath = "%s/%s" % (moduleName, settingName)
        slicer.app.settings().setValue(settingPath, settingValue)

    @staticmethod
    def settingGetOrSetDefault(moduleName, settingName, settingDefaultValue=None):
        '''Try to find the value of a setting in Slicer and, if it does not exist, set it to the settingDefaultValue (optional)'''
        settingPath = "%s/%s" % (moduleName, settingName)
        setting = slicer.app.settings().value(settingPath)
        if setting is not None:
            return setting  # The setting was already initialized

        if settingDefaultValue is not None:
            slicer.app.settings().setValue(settingPath, settingDefaultValue)

        return settingDefaultValue

    @staticmethod
    def isSlicerACILLoaded():
        """ Check the existence of the common ACIL module
        :return: True if the module is found
        """
        return hasattr(slicer.modules, "acil_")

    @staticmethod
    def logDevelop(message, includePythonConsole=False):
        """ Log a message when we Slicer is in Development mode.
        If includePythonConsole, also prints
        @param message:
        """
        if SlicerUtil.IsDevelopment:
            logging.debug(message)
            if includePythonConsole:
                print(message)

    #######################################
    #### CLI modules
    #######################################
    @staticmethod
    def isCLIAvailable(cliName):
        """ Check if a CLI module is available in this Slicer installation
        :param cliName: name of the module (ex: "GenerateMedianFilteredImage")
        :return: Boolean
        """
        return hasattr(slicer.modules, cliName.lower())

    @staticmethod
    def getCLIModule(cliName):
        """ Get a CLI module (to be used in slicer.cli.run for example)
        :param cliName: name of the module (ex: "GenerateMedianFilteredImage")
        :return: module. If it is not available, a CLINotAvailableError is raised
        """
        if not SlicerUtil.isCLIAvailable(cliName):
            raise CLINotAvailableError("The program {} is not available. Please check that the Chest Imaging Platform extension "
                                       "was completely installed for this version of Slicer.".format(cliName))
        return getattr(slicer.modules, cliName.lower())

    @staticmethod
    def runCLI(cliName, parameters):
        """ Run a CLI module and wait until it finishes. The CLI node is removed from the scene
        :param cliName: name of the module (ex: "GenerateMedianFilteredImage")
        :param parameters: dictionary of parameters
        If the module is not available, a CLINotAvailableError is raised. If it fails, a CLIExecutionError is raised
        """
        module = SlicerUtil.getCLIModule(cliName)
        cliNode = slicer.cli.runSync(module, None, parameters, update_display=False)
        try:
            if cliNode.GetStatus() & cliNode.ErrorsMask or cliNode.GetStatus() == cliNode.Cancelled:
                raise CLIExecutionError("The execution of {} failed: {}\n{}".format(
                    cliName, cliNode.GetStatusString(), cliNode.GetErrorText()))
        finally:
            slicer.mrmlScene.RemoveNode(cliNode)

    #######################################
    #### Volumes
    #######################################
    @staticmethod
    def setActiveVolumeIds(volumeId, labelmapId=None):
        """
        Display the volume and labelmap specified
        :param volumeId:
        :param labelmapId:
        :return:
        """
        SlicerUtil.displayBackgroundVolume(volumeId)
        SlicerUtil.displayLabelmapVolume(labelmapId)
        # selectionNode = slicer.app.applicationLogic().GetSelectionNode()
        # if volumeId is not None and volumeId != "":
        #     selectionNode.SetReferenceActiveVolumeID(volumeId)
        # if labelmapId is not None and labelmapId != "":
        #     selectionNode.SetReferenceActiveLabelVolumeID(labelmapId)
        #slicer.app.applicationLogic().PropagateVolumeSelection(0)      # This line stopped working in Slicer 4.6

    @staticmethod
    def saveNewNode(vtkMRMLScalarVolumeNode, fileName):
        """Save a new scalar node in a file and add it to the scene"""
        storageNode = vtkMRMLScalarVolumeNode.CreateDefaultStorageNode()
        storageNode.SetScene(slicer.mrmlScene)
        slicer.mrmlScene.AddNode(storageNode)
        vtkMRMLScalarVolumeNode.SetAndObserveStorageNodeID(storageNode.GetID())
        storageNode.SetFileName(fileName)
        # Save the file
        storageNode.WriteData(vtkMRMLScalarVolumeNode)

    @staticmethod
    def cloneVolume(volumeNode, copyVolumeName, mrmlScene=None, cloneImageData=True, addToScene=True):
        """ Clone a scalar node or a labelmap and add it to the scene.
        If no scene is passed, slicer.mrmlScene will be used.
        This method was implemented following the same guidelines as in slicer.modules.volumes.logic().CloneVolume(),
        but it is also valid for labelmap nodes
        :param volumeNode: original node
        :param copyVolumeName: desired name of the labelmap (with a suffix if a node with that name already exists in the scene)
        :param mrmlScene: slicer.mrmlScene by default
        :param cloneImageData: clone also the vtkImageData node
        :param addToScene: add the cloned volume to the scene (default: True)
        :return: cloned volume
        """
        scene = slicer.mrmlScene if mrmlScene is None else mrmlScene

        # Clone DisplayNode
        displayNode = volumeNode.GetDisplayNode()
        displayNodeCopy = None
        if displayNode is not None:
            displayNodeCopy = scene.CreateNodeByClass(displayNode.GetClassName())
            displayNodeCopy.CopyWithScene(displayNode)
            scene.AddNode(displayNodeCopy)

        # Clone volumeNode
        clonedVolume = scene.CreateNodeByClass(volumeNode.GetClassName())
        clonedVolume.CopyWithScene(volumeNode)

        # clonedVolume.SetName(scene.GetUniqueNameByString(copyVolumeName))
        clonedVolume.SetName(copyVolumeName)
        if displayNodeCopy is not None:
            clonedVolume.SetAndObserveDisplayNodeID(displayNodeCopy.GetID())
        else:
            clonedVolume.SetAndObserveDisplayNodeID(None)
        # The storage node belongs to the original volume: if it was shared, saving the copy would overwrite the original file
        clonedVolume.SetAndObserveStorageNodeID(None)

        # Clone imageData
        if cloneImageData:
            imageData = volumeNode.GetImageData()
            if imageData is not None:
                clonedImageData = vtk.vtkImageData()
                clonedImageData.DeepCopy(imageData)
                clonedVolume.SetAndObserveImageData(clonedImageData)
            else:
                clonedVolume.SetAndObserveImageData(None)

        # Return result
        if addToScene:
            scene.AddNode(clonedVolume)
        return clonedVolume

    # @staticmethod
    # def createVolumeFromScratch(volumeName, imageSize, imageSpacing, isLabelmap=False):
    #     # imageSize = [512, 512, 512]
    #     # imageSpacing = [1.0, 1.0, 1.0]
    #     voxelType = vtk.VTK_UNSIGNED_INT if isLabelmap else vtk.VTK_INT
    #     # Create an empty image volume
    #     imageData = vtk.vtkImageData()
    #     imageData.SetDimensions(imageSize)
    #     imageData.AllocateScalars(voxelType, 1)
    #     thresholder = vtk.vtkImageThreshold()
    #     thresholder.SetInputData(imageData)
    #     thresholder.SetInValue(0)
    #     thresholder.SetOutValue(0)
    #     # Create volume node
    #     volumeNode = slicer.vtkMRMLScalarVolumeNode()
    #     volumeNode.SetName(volumeName)
    #     volumeNode.SetSpacing(imageSpacing)
    #     volumeNode.SetImageDataConnection(thresholder.GetOutputPort())
    #     # Add volume to scene
    #     slicer.mrmlScene.AddNode(volumeNode)
    #     displayNode = slicer.vtkMRMLScalarVolumeDisplayNode()
    #     slicer.mrmlScene.AddNode(displayNode)
    #     colorNode = SlicerUtil.getNode('vtkMRMLColorTableNodeLabels') if isLabelmap else SlicerUtil.getNode('vtkMRMLColorTableNodeGrey')
    #     displayNode.SetAndObserveColorNodeID(colorNode.GetID())
    #     volumeNode.SetAndObserveDisplayNodeID(displayNode.GetID())
    #     volumeNode.CreateDefaultStorageNode()
    #     return volumeNode

    @staticmethod
    def getLabelmapFromScalar(vtkMRMLScalarVolumeNode, nodeName=""):
        """ Convert a vtkMRMLScalarVolumeNode node in an equivalent vtkMRMLLabelMapVolumeNode
        :param vtkMRMLScalarVolumeNode:
        :param nodeName: name of the result node (default: scalarNodeName_lm)
        :return: vtkMRMLLabelMapVolumeNode
        """
        logic = slicer.modules.volumes.logic()
        if not nodeName:
            nodeName = vtkMRMLScalarVolumeNode.GetName() + "_labelmap"

        node = logic.CreateAndAddLabelVolume(vtkMRMLScalarVolumeNode, nodeName)
        # Make sure that the node name is correct, because sometimes the scene adds a suffix
        node.SetName(nodeName)
        return node


    @staticmethod
    def getFirstActiveVolumeId():
        """
        Return the first active volume id in a visible window (following SlicerUtil.preferredWidgetKeysOrder)
        @return: volume id or None if there is no active volume
        """
        lm = slicer.app.layoutManager()
        if lm is None:
            return None
        for slice in SlicerUtil.preferredWidgetKeysOrder:
            widget = lm.sliceWidget(slice)
            if widget.visible:
                volumeId = SlicerUtil.getActiveVolumeIdInSlice(slice)
                if volumeId:
                    return volumeId
        return None

    @staticmethod
    def getFirstActiveLabelmapId():
        """
        Return the first active labelmap id (searching in Red, Yellow and Green windows)
        @return: labelmap id or None if there is no active labelmap
        """
        lm = slicer.app.layoutManager()
        if lm is None:
            return None
        for slice in SlicerUtil.preferredWidgetKeysOrder:
            widget = lm.sliceWidget(slice)
            if widget.visible:
                volumeId = SlicerUtil.getActiveLabelmapIdInSlice(slice)
                if volumeId:
                    SlicerUtil.logDevelop("Found active labelmap {} in slice {}".format(volumeId, slice), includePythonConsole=True)
                    return volumeId
        return None


    @staticmethod
    def getActiveVolumeIdInSlice(sliceName):
        """ Get the active volume in a 2D Slice (background if possible, foreground otherwise)
        :param sliceName: typically "Red", "Green" or "Yellow"
        :return: volume node id or None
        """
        layoutManager = slicer.app.layoutManager()
        compositeNode = layoutManager.sliceWidget(sliceName).mrmlSliceCompositeNode()
        node = compositeNode.GetBackgroundVolumeID()
        if node is not None:
            return node
        # If background is None, try foreground
        node = compositeNode.GetForegroundVolumeID()
        return node

    @staticmethod
    def getActiveLabelmapIdInSlice(sliceName):
        """ Get the active labelmap in a 2D Slice
        :param sliceName: typically "Red", "Green" or "Yellow"
        :return: labelmap node id or None
        """
        layoutManager = slicer.app.layoutManager()
        compositeNode = layoutManager.sliceWidget(sliceName).mrmlSliceCompositeNode()
        return compositeNode.GetLabelVolumeID()

    @staticmethod
    def getActiveVolumeIdInRedSlice():
        """ Get the active volume in the Red Slice (background if possible, foreground otherwise)
        :return: volume node id or None
        """
        return SlicerUtil.getActiveVolumeIdInSlice("Red")

    @staticmethod
    def getFirstScalarNode():
        """ Get the first vtkMRMLScalarVolumeNode in the scene
        :return: node or None
        """
        nodes = slicer.mrmlScene.GetNodesByClass("vtkMRMLScalarVolumeNode")
        nodes.UnRegister(None)
        if nodes.GetNumberOfItems() > 0:
            return nodes.GetItemAsObject(0)
        return None

    @staticmethod
    def getFirstLabelmapNode():
        """ Get the first vtkMRMLLabelMapVolumeNode in the scene
        :return: node or None
        """
        nodes = slicer.mrmlScene.GetNodesByClass("vtkMRMLLabelMapVolumeNode")
        nodes.UnRegister(None)
        if nodes.GetNumberOfItems() > 0:
            return nodes.GetItemAsObject(0)
        return None

    @staticmethod
    def getNode(nodeNameOrID):
        """
        Get a node given its id or its exact name. The ids have priority. Wildcards are not supported.
        Use the id whenever it is possible, because the name of a node is not unique.
        :param nodeNameOrID: str. Id or exact name of the node
        :return: node or None if it is not found. If there are several nodes with the same name, the last one that was added
        """
        if not nodeNameOrID:
            return None
        node = slicer.mrmlScene.GetNodeByID(nodeNameOrID)
        if node:
            return node
        nodes = slicer.mrmlScene.GetNodesByName(nodeNameOrID)
        nodes.UnRegister(None)
        n = nodes.GetNumberOfItems()
        if n == 0:
            return None
        if n > 1:
            logging.warning("There are {} nodes with the name '{}'. The last one will be used".format(n, nodeNameOrID))
        return nodes.GetItemAsObject(n - 1)

    @staticmethod
    def isOtherVolumeVisible(volumeId):
        """
        Check if there is a background volume visible in ANY of the VISIBLE slice widgets (Red, Yellow, Green) that is
        different from the specified
        :param volumeId:
        :return: True if there is any volume visible that is not the passed one
        """
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            return False
        for slice in layoutManager.sliceViewNames():
            if layoutManager.sliceWidget(slice).visible and SlicerUtil.getActiveVolumeIdInSlice(slice) != volumeId:
                return True
        return False

    @staticmethod
    def filterVolumeName(name):
        """ Remove the suffixes that Slicer could introduce in a volume name (ex: myVolume_1)
        @param name: current name in Slicer
        @return: name without suffixes
        """
        import re
        expr = r"^(.*)(_\d+)$"
        m = re.search(expr, name)
        if m:
            # There is suffix. Remove it (only at the end of the name)
            return m.group(1)
        # No suffix
        return name

    @staticmethod
    def getCaseNameFromLabelmap(labelmap_name):
        """ Get the case name from a labelmap
        @param labelmap_name:
        @return: case name
        """
        name = SlicerUtil.filterVolumeName(labelmap_name)
        return Util.get_case_name_from_labelmap(name)

    @staticmethod
    def getNodesByClass(className, includeSubclasses=False):
        """
        Get a list with all the "className" nodes available in the scene.
        Just a more convenient way of using the GetNodesByClass method
        @param className: name of the class
        @param includeSubclasses: include also the subclasses
        @return:
        """
        l = []
        col = slicer.mrmlScene.GetNodesByClass(className)
        col.UnRegister(None)
        for i in range(col.GetNumberOfItems()):
            item = col.GetItemAsObject(i)
            if includeSubclasses:
                # Always append (subclasses included)
                l.append(item)
            else:
                # Make sure that the node is not a subclass
                if item.GetClassName() == className:
                    l.append(item)
        return l

    @staticmethod
    def isExtensionMatch(labelmapNode, key):
        """ Check if a labelmap node meets one of the ACIL given labelmap conventions
        @param labelmapNode:
        @param key: convention key (see Util.file_conventions_extensions)
        @return: Bool
        """
        name = SlicerUtil.filterVolumeName(labelmapNode.GetName())
        lmExt = name.split('_')[-1]
        ext = Util.file_conventions_extensions[key].split('.')[0]
        return ext == ("_" + lmExt)

    @staticmethod
    def clearVolume(volumeNode):
        slicer.modules.volumes.logic().ClearVolumeImageData(volumeNode)

    #######################################
    #### Fiducials
    #######################################
    @staticmethod
    def getRootAnnotationsNode():
        """ The Annotations module was removed from Slicer. The method is kept only to give a clear message """
        raise NotImplementedError("The Annotations module is not available in this version of Slicer. "
                                  "Use CIP.logic.VolumeRulers to create rulers")

    @staticmethod
    def __setMarkupsMode__(isFiducialsMode, fiducialClass, keepFiducialsModeOn):
        """ Activate fiducials mode.
        When activateFiducials==True, the mouse cursor will be ready to add fiducials. Also, if
        keepFiducialsModeOn==True, then the cursor will be still in Fiducials mode until we deactivate it by
        calling setFiducialsMode with activateFiducials=False
        :param isFiducialsMode: True for "fiducials mode". False for a regular use
        :fiducialClass: "vtkMRMLMarkupsFiducialNode", "vtkMRMLMarkupsLineNode"...
        :param keepFiducialsModeOn: when True, we can add an unlimited number of fiducials. Otherwise after adding the
        first fiducial we will come back to the regular state
        """
        applicationLogic = slicer.app.applicationLogic()
        interactionNode = applicationLogic.GetInteractionNode()
        if isFiducialsMode:
            # The active node is kept if it belongs to this class. Otherwise Slicer creates a new one with the first click
            applicationLogic.GetSelectionNode().SetReferenceActivePlaceNodeClassName(fiducialClass)
            if keepFiducialsModeOn:
                interactionNode.SwitchToPersistentPlaceMode()
            else:
                interactionNode.SwitchToSinglePlaceMode()
        else:
            interactionNode.SwitchToViewTransformMode()

    @staticmethod
    def setFiducialsCursorMode(isFiducialsMode, keepFiducialsModeOn=False):
        """ Activate fiducials mode.
        When activateFiducials==True, the mouse cursor will be ready to add fiducials. Also, if
        keepFiducialsModeOn==True, then the cursor will be still in Fiducials mode until we deactivate it by
        calling setFiducialsMode with activateFiducials=False
        :param isFiducialsMode: True for "fiducials mode". False for a regular use
        :param keepFiducialsModeOn: when True, we can add an unlimited number of fiducials. Otherwise after adding the
        first fiducial we will come back to the regular state
        """
        SlicerUtil.__setMarkupsMode__(isFiducialsMode, "vtkMRMLMarkupsFiducialNode", keepFiducialsModeOn)

    @staticmethod
    def setCrosshairCursor(isActive):
        """Turn on or off the crosshair and enable navigation mode
        by manipulating the scene's singleton crosshair node.
        :param isActive: enable / disable crosshair (boolean value)
        """
        crosshairNode = slicer.mrmlScene.GetFirstNodeByClass('vtkMRMLCrosshairNode')
        if crosshairNode:
            crosshairNode.SetCrosshairMode(int(isActive))

    @staticmethod
    def setRulersMode(isRulersMode, keepFiducialsModeOn=False):
        """ Activate fiducials ruler mode.
        When activateFiducials==True, the mouse cursor will be ready to add fiducials. Also, if
        keepFiducialsModeOn==True, then the cursor will be still in Fiducials mode until we deactivate it by
        calling setFiducialsMode with activateFiducials=False
        :param isRulersMode: True for "fiducials mode". False for a regular use
        :param keepFiducialsModeOn: when True, we can add an unlimited number of fiducials. Otherwise after adding the
        first fiducial we will come back to the regular state
        """
        SlicerUtil.__setMarkupsMode__(isRulersMode, "vtkMRMLMarkupsLineNode", keepFiducialsModeOn)

    #######################################
    #### GUI / Layout
    #######################################
    @staticmethod
    def refreshActiveWindows():
        """ Refresh all the windows currently visible to the user"""
        slicer.app.processEvents()
        lm = slicer.app.layoutManager()
        if lm is None:
            return
        for windowName in lm.sliceViewNames():
            slice = lm.sliceWidget(windowName)
            if not slice.isHidden():
                slice.repaint()

    @staticmethod
    def getIcon(iconName, isSystemIcon=False):
        """ Build a new QIcon from the common CIP icons library or from the Slicer system icons
        :param iconName: name of the file (ex: previous.png)
        :param isSystemIcon: True if the icon belongs to the Slicer library. The available files can be found in the
        folder "/Users/Jorge/Projects/BWH/Slicer/Libs/MRML/Widgets/Resources/Icons".
        isSystemIcon=False for CIP icons (in "SlicerCIP/Scripted/CIP_/CIP/ui/Resources/Icons/")
        :return: QIcon object
        """
        if not isSystemIcon:
            return qt.QIcon(os.path.join(SlicerUtil.CIP_ICON_DIR, iconName))
        return qt.QIcon(":/Icons/" + iconName)

    @staticmethod
    def changeLayout(layoutNumber):
        """ Change the general layout in Slicer
        :param layoutNumber: layout id number
        """
        applicationLogic = slicer.app.applicationLogic()
        interactionNode = applicationLogic.GetInteractionNode()
        interactionNode.Reset(None)
        layoutManager = slicer.app.layoutManager()
        if layoutManager is None:
            return
        layoutManager.setLayout(layoutNumber)
        # Call this function to force the refresh of properties like the field of view of the sliceNodes
        slicer.app.processEvents()

    @staticmethod
    def changeLayoutToFourUp():
        SlicerUtil.changeLayout(slicer.vtkMRMLLayoutNode.SlicerLayoutFourUpView)

    @staticmethod
    def changeLayoutToAxial():
        SlicerUtil.changeLayout(6)

    @staticmethod
    def changeLayoutToSagittal():
        SlicerUtil.changeLayout(7)

    @staticmethod
    def changeLayoutToCoronal():
        SlicerUtil.changeLayout(8)

    @staticmethod
    def changeContrastWindow(window, level):
        """ Adjust the window contrast level in the range min-max.
        Note: it takes the first visible node in 2D windows (the volumes without a display node are skipped)
        :param window: size of the window
        :param level: center of the window
        """
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            v = compNode.GetBackgroundVolumeID()
            volumeNode = slicer.mrmlScene.GetNodeByID(v) if v else None
            displayNode = volumeNode.GetDisplayNode() if volumeNode is not None else None
            if displayNode is not None:
                displayNode.AutoWindowLevelOff()
                displayNode.SetWindow(window)
                displayNode.SetLevel(level)
                return

    @staticmethod
    def jumpToSlice(widgetName, slice):
        """ Jump one of the three 2D windows to a number of slice.
        :param widgetName: "Red", "Yellow" or "Green"
        :param slice: number of slice (RAS coords)
        """
        layoutManager = slicer.app.layoutManager()
        widget = layoutManager.sliceWidget(widgetName)
        widgetSliceNode = widget.sliceLogic().GetLabelLayer().GetSliceNode()
        if widgetName == "Red":
            widgetSliceNode.JumpSlice(0, 0, slice)
        elif widgetName == "Yellow":
            widgetSliceNode.JumpSlice(slice, 0, 0)
        elif widgetName == "Green":
            widgetSliceNode.JumpSlice(0, slice, 0)

    @staticmethod
    def jumpToSeed(coords):
        """ Position all the 2D windows in a RAS coordinate, and also centers the windows around
        :param coord: array/list/tuple that contains a RAS coordinate
        """
        for sliceNode in SlicerUtil.getNodesByClass("vtkMRMLSliceNode"):
            sliceNode.JumpSliceByCentering(coords[0], coords[1], coords[2])

    @staticmethod
    def centerAllVolumes():
        """ Center all the volumes that are currently visible in the 2D Windows
        """
        lm = slicer.app.layoutManager()
        if lm is None:
            return
        for sliceView in lm.sliceViewNames():
            lm.sliceWidget(sliceView).sliceLogic().FitSliceToAll()

    @staticmethod
    def displayBackgroundVolume(volumeNodeId):
        """
        Set an active scalar volume in the background
        :param volumeNodeId:
        """
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetBackgroundVolumeID(volumeNodeId)

    @staticmethod
    def displayForegroundVolume(volumeNodeId, opacity=1.0):
        """ Display a scalar or a labelmap in all the 2D windows as Foreground with an optional opacity
        :param volumeNodeId: scalar node or labelmap id
        :param opacity: 0.0-1.0 value
        """
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetForegroundVolumeID(volumeNodeId)
            compNode.SetForegroundOpacity(opacity)

    @staticmethod
    def displayLabelmapVolume(labelmapNodeId):
        """ Display a labelmap in all the 2D windows with an optional opacity
        :param volumeNodeId: labelmap id
        """
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetLabelVolumeID(labelmapNodeId)


    @staticmethod
    def changeLabelmapOpacity(opacity):
        """ Change the labelmap opacity in all the 2D windows
        @param opacity:
        @return:
        """
        for compNode in SlicerUtil.getNodesByClass("vtkMRMLSliceCompositeNode"):
            compNode.SetLabelOpacity(opacity)

    @staticmethod
    def getLabelmapOpacity():
        """ Get the current labelmap opacity using the first visible compositeNode following SlicerUtil.preferredWidgetKeysOrder
        @return:
            Labelmap opacity of the first visible compositeNode or None if there is any unexpected problem
        """
        try:
            lm = slicer.app.layoutManager()
            for slice in SlicerUtil.preferredWidgetKeysOrder:
                widget = lm.sliceWidget(slice)
                if widget.visible:
                    return widget.mrmlSliceCompositeNode().GetLabelOpacity()
            return None
        except:
            return None
    @staticmethod
    def is3DViewVisible():
        """
        True if there is at least a 3D view currently visible
        @return: Boolean
        """
        lm = slicer.app.layoutManager()
        if lm.threeDViewCount == 0:
            return False
        return lm.threeDWidget(0).visible

    @staticmethod
    def showCornerAnnotations(show):
        """
        Show/Hide the volume/labelmap names in all the slice view windows
        :param show: bool. Show/hide the annotations
        """
        lm = slicer.app.layoutManager()
        for key in lm.sliceViewNames():
            sliceView = lm.sliceWidget(key).sliceView()
            sliceView.cornerAnnotation().SetVisibility(show)
            sliceView.scheduleRender()

    @staticmethod
    def showToolbars(show):
        """ Show/hide all the superior toolbars in the Slicer GUI
        @param show:
        """
        for toolbar in slicer.util.mainWindow().findChildren('QToolBar'):
            toolbar.setVisible(show)

    @staticmethod
    def createNewColormapNode(nodeName, numberOfColors=0):
        """ Create a new empty color map node
        @param nodeName: name of the node to be created
        @param numberOfColors: total number of colors of the color node (it can be set later)
        @return: new node
        """
        colorNode = slicer.mrmlScene.CreateNodeByClass("vtkMRMLColorTableNode")
        slicer.mrmlScene.AddNode(colorNode)
        colorNode.SetName(nodeName)
        colorNode.SetTypeToUser()
        colorNode.SetNumberOfColors(numberOfColors)
        return colorNode

    @staticmethod
    def getInteractor(sliceNodeID):
        """
        Get the interactor for a slice node
        @param sliceNodeID: str. SliceNode id
        @return: vtkRenderWindowInteractor object
        """
        layoutManager = slicer.app.layoutManager()
        try:
            sliceNode = slicer.mrmlScene.GetNodeByID(sliceNodeID)
            return layoutManager.sliceWidget(sliceNode.GetLayoutName()).sliceView().interactor()
        except:
            logging.warning("Iterator for {} could not be obtained".format(sliceNodeID))
            return None

    #######################################
    #### Testing
    #######################################
    @staticmethod
    def downloadVolumeForTests(downloadWhenCached=False, tryUsingACILNavigator=True, widget=None):
        """ Download a sample volume for testing purposes.
        The first option will be to use the ACIL caseNavigatorWidget (unless tryUsingACILNavigator==False).
        Otherwise, it will download the CT chest scan of the Sample Data module
        @param downloadWhenCached: download the case even if it's been previously downloaded (only for the case navigator)
        @param tryUsingACILNavigator: try to use case the ACIL case navigator as the primary source for data
        @param widget: Parent widget where the navigator could be included
        @return: loaded volume
        """
        volume = None
        if tryUsingACILNavigator and SlicerUtil.isSlicerACILLoaded():
            try:
                logging.info("Trying to use the case navigator to download the case...")
                # Try first with case navigator (not necessarily included!)
                downloadButton = slicer.util.findChildren(widget, "downloadSingleCaseButton")[0]
                caseIdTxt = slicer.util.findChildren(widget, "singleCaseIdTxt")[0]
                studyButton = slicer.util.findChildren(widget, "studyIdButton_COPDGene")[0]
                studyButton.click()
                caseId = "11488P_INSP_STD_HAR_COPD"
                caseIdTxt.setText(caseId)
                if downloadWhenCached:
                    # Disable cache to always force the download
                    cbCache = slicer.util.findChildren(widget, "cbCacheMode")[0]
                    cbCache.setChecked(False)
                downloadButton.click()
                volume = SlicerUtil.getNode(caseId)
            except Exception as ex:
                logging.info("Case Navigator failed ({0}). Downloading web case...".format(ex))
        if volume is None:
            # Use the public chest CT of the Sample Data module
            import SampleData
            volume = SampleData.SampleDataLogic().downloadSample("CTChest")
        return volume

    @staticmethod
    def findChildren(widget=None, name="", text="", title="", className=""):
        """ Return a list of child widgets that meet all the given criteria.
        If no criteria are given, the function will return all the child widgets.
        The function applies an "and" filter, instead of the previous "or" behavior
        (see http://slicer-devel.65872.n3.nabble.com/Changing-the-behavior-of-slicer-util-findChildren-td4036266.html
        for additional info)
        :param widget: parent widget where the widgets will be searched
        :param name: name attribute of the widget
        :param text: text attribute of the widget
        :param title: title attribute of the widget
        :param className: className() attribute of the widget
        :return: list with all the widgets that meet all the given criteria.
        """
        return slicer.util.findChildren(widget, name=name, text=text, title=title, className=className)

    @staticmethod
    def findChild(widget=None, name="", text="", title="", className=""):
        """ Return a single child widget that meet all the given criteria.
        If there is more than one widget that matches the conditions, an Exception is raised.
        If there is no widget that matches the conditions, the method returns None.
        :param widget: parent widget where the widgets will be searched
        :param name: name attribute of the widget
        :param text: text attribute of the widget
        :param title: title attribute of the widget
        :param className: className() attribute of the widget
        :return: single widget that meet all the given criteria (or None otherwise)
        """
        results = SlicerUtil.findChildren(widget, name, text, title, className)
        if len(results) == 0:
            return None
        if len(results) > 1:
            raise Exception("There is more than one widget that matches the given conditions")
        return results[0]

